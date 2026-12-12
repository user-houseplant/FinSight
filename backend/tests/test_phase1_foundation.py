from collections.abc import Generator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import Settings
from app.core.database import Base, get_db
from app.main import app
from app.services.seed_categories import seed_system_categories


@pytest.fixture()
def client(tmp_path: Path) -> Generator[TestClient, None, None]:
    db_path = tmp_path / "test_finsight.db"
    engine = create_engine(
        f"sqlite:///{db_path}",
        connect_args={"check_same_thread": False},
    )

    @event.listens_for(engine, "connect")
    def _fk_on(dbapi_connection, _connection_record):
        cur = dbapi_connection.cursor()
        cur.execute("PRAGMA foreign_keys=ON")
        cur.close()

    Base.metadata.create_all(bind=engine)
    TestingSessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False, class_=Session)

    with TestingSessionLocal() as db:
        seed_system_categories(db)

    def override_get_db() -> Generator[Session, None, None]:
        db = TestingSessionLocal()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[get_db] = override_get_db
    with TestClient(app) as test_client:
        yield test_client
    app.dependency_overrides.clear()
    engine.dispose()


def _register_user(client: TestClient, email: str, password: str = "StrongPass123!", full_name: str = "Aarav Mehta") -> dict:
    res = client.post(
        "/api/v1/auth/register",
        json={
            "email": email,
            "password": password,
            "full_name": full_name,
            "preferred_currency": "INR",
        },
    )
    assert res.status_code == 201, res.text
    return res.json()


def test_health_endpoint(client: TestClient) -> None:
    res = client.get("/health")
    assert res.status_code == 200
    assert res.json()["status"] == "ok"


def test_auth_lifecycle_and_refresh_cookie(client: TestClient) -> None:
    reg = _register_user(client, "aarav@example.com")
    token = reg["access_token"]
    assert reg["user"]["email"] == "aarav@example.com"
    assert reg["user"]["active_data_mode"] == "real"

    me = client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {token}"})
    assert me.status_code == 200
    assert me.json()["full_name"] == "Aarav Mehta"

    # Refresh token cookie should issue a fresh access token
    refreshed = client.post("/api/v1/auth/refresh")
    assert refreshed.status_code == 200
    assert refreshed.json()["access_token"]

    # Logout clears cookie
    logout = client.post("/api/v1/auth/logout")
    assert logout.status_code == 204
    after_logout = client.post("/api/v1/auth/refresh")
    assert after_logout.status_code == 401

    # Login succeeds with valid credentials, fails with wrong password
    bad_login = client.post(
        "/api/v1/auth/login",
        json={"email": "aarav@example.com", "password": "WrongPassword"},
    )
    assert bad_login.status_code == 401

    good_login = client.post(
        "/api/v1/auth/login",
        json={"email": "aarav@example.com", "password": "StrongPass123!"},
    )
    assert good_login.status_code == 200
    assert good_login.json()["user"]["email"] == "aarav@example.com"


def test_tenant_isolation_and_account_crud(client: TestClient) -> None:
    user_a = _register_user(client, "usera@example.com", full_name="User A")
    headers_a = {"Authorization": f"Bearer {user_a['access_token']}"}

    create_res = client.post(
        "/api/v1/accounts",
        headers=headers_a,
        json={
            "name": "HDFC Savings",
            "account_type": "savings",
            "institution": "HDFC Bank",
            "currency": "INR",
            "current_balance": "125000.50",
        },
    )
    assert create_res.status_code == 201
    account_id = create_res.json()["id"]

    user_b = _register_user(client, "userb@example.com", full_name="User B")
    headers_b = {"Authorization": f"Bearer {user_b['access_token']}"}

    # User B must not see or modify User A's account
    list_b = client.get("/api/v1/accounts", headers=headers_b)
    assert list_b.status_code == 200
    assert list_b.json()["accounts"] == []

    patch_b = client.patch(
        f"/api/v1/accounts/{account_id}",
        headers=headers_b,
        json={"name": "Hijacked"},
    )
    assert patch_b.status_code == 404

    # User A can update and inspect total balance
    patch_a = client.patch(
        f"/api/v1/accounts/{account_id}",
        headers=headers_a,
        json={"current_balance": "130000.00"},
    )
    assert patch_a.status_code == 200
    assert patch_a.json()["current_balance"] == "130000.00"


def test_demo_vs_real_mode_isolation_and_purge(client: TestClient) -> None:
    user = _register_user(client, "mode@example.com")
    headers = {"Authorization": f"Bearer {user['access_token']}"}

    # Create real account
    real_acc = client.post(
        "/api/v1/accounts",
        headers=headers,
        json={"name": "ICICI Salary", "account_type": "savings", "current_balance": "85000.00"},
    )
    assert real_acc.status_code == 201

    # Switch to demo mode and create a demo account
    mode_demo = client.post("/api/v1/workspace/mode", headers=headers, json={"mode": "demo"})
    assert mode_demo.status_code == 200
    assert mode_demo.json()["active_data_mode"] == "demo"

    demo_acc = client.post(
        "/api/v1/accounts",
        headers=headers,
        json={"name": "Demo Checking", "account_type": "checking", "current_balance": "50000.00"},
    )
    assert demo_acc.status_code == 201
    assert demo_acc.json()["is_demo"] is True

    # Demo mode listing shows only demo accounts
    demo_list = client.get("/api/v1/accounts", headers=headers).json()
    assert len(demo_list["accounts"]) == 1
    assert demo_list["accounts"][0]["name"] == "Demo Checking"

    # Purge real data must keep demo account intact and delete only real account
    purge = client.request(
        "DELETE",
        "/api/v1/workspace/purge-real-data",
        headers=headers,
        json={"confirm": "DELETE_MY_DATA"},
    )
    assert purge.status_code == 200
    assert purge.json()["deleted_accounts"] == 1

    status_res = client.get("/api/v1/workspace/status", headers=headers).json()
    assert status_res["real_account_count"] == 0
    assert status_res["demo_account_count"] == 1


def test_system_categories_seeded(client: TestClient) -> None:
    user = _register_user(client, "cats@example.com")
    headers = {"Authorization": f"Bearer {user['access_token']}"}
    res = client.get("/api/v1/categories", headers=headers)
    assert res.status_code == 200
    slugs = {item["slug"] for item in res.json()}
    assert {"salary-income", "rent-housing", "food-dining", "transfers"}.issubset(slugs)


def test_postgres_url_scheme_normalization() -> None:
    s1 = Settings(database_url="postgres://user:pass@host:5432/db")
    assert s1.database_url == "postgresql+psycopg://user:pass@host:5432/db"
    s2 = Settings(database_url="postgresql://user:pass@host:5432/db")
    assert s2.database_url == "postgresql+psycopg://user:pass@host:5432/db"
