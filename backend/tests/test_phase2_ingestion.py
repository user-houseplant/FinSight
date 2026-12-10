import json
from collections.abc import Generator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event
from sqlalchemy.orm import Session, sessionmaker

from app.core.database import Base, get_db
from app.main import app
from app.services.merchant_normalizer import normalize_merchant
from app.services.seed_categories import seed_system_categories


@pytest.fixture()
def client(tmp_path: Path) -> Generator[TestClient, None, None]:
    db_path = tmp_path / "test_phase2.db"
    engine = create_engine(f"sqlite:///{db_path}", connect_args={"check_same_thread": False})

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


def _auth_headers(client: TestClient, email: str = "phase2@example.com") -> dict[str, str]:
    res = client.post(
        "/api/v1/auth/register",
        json={
            "email": email,
            "password": "StrongPassword123!",
            "full_name": "Meera Nair",
            "preferred_currency": "INR",
        },
    )
    assert res.status_code == 201
    token = res.json()["access_token"]
    return {"Authorization": f"Bearer {token}"}


def test_merchant_normalization_and_fuzzy_matching() -> None:
    zomato = normalize_merchant("UPI/412345678901/ZOMATO/zomato@okicici")
    assert zomato.canonical_name == "Zomato"
    assert zomato.suggested_category_slug == "food-dining"

    instamart = normalize_merchant("UPI/9988112233/SWIGGY INSTAMART/instamart@okaxis")
    assert instamart.canonical_name == "Swiggy Instamart"
    assert instamart.suggested_category_slug == "groceries"

    existing = {"blue_ocean_cafe": ("Blue Ocean Cafe", "food-dining")}
    fuzzy = normalize_merchant("POS 4111XXXX1234 BLUE OCEAN CAFE BLR", existing_merchants=existing)
    assert fuzzy.normalized_key == "blue_ocean_cafe"
    assert fuzzy.canonical_name == "Blue Ocean Cafe"


def test_csv_preview_commit_dedup_and_same_day_preservation(client: TestClient) -> None:
    headers = _auth_headers(client)
    acc_res = client.post(
        "/api/v1/accounts",
        headers=headers,
        json={"name": "HDFC Savings", "account_type": "savings", "current_balance": "0.00"},
    )
    assert acc_res.status_code == 201
    account_id = acc_res.json()["id"]

    csv_content = (
        "Date,Narration,Withdrawal Amt.,Deposit Amt.,Closing Balance\n"
        "01/11/2026,NEFT CR-HDFC0009911-ACME CORP-SALARY,,100000.00,150000.00\n"
        "02/11/2026,UPI/111222333444/SWIGGY/swiggy@okaxis,350.00,,149650.00\n"
        "02/11/2026,UPI/111222333444/SWIGGY/swiggy@okaxis,350.00,,149300.00\n"
        "03/11/2026,HDFC BANK CREDIT CARD BILL PAYMENT,12000.00,,137300.00\n"
        "04/11/2026,=HYPERLINK(\"http://evil.local\") MYSTERY SHOP,499.00,,136801.00\n"
    ).encode("utf-8")

    # Preview
    prev = client.post(
        "/api/v1/uploads/preview",
        headers=headers,
        files={"file": ("hdfc.csv", csv_content, "text/csv")},
    )
    assert prev.status_code == 200, prev.text
    prev_data = prev.json()
    assert prev_data["bank_format"] == "hdfc_india"
    assert prev_data["total_rows"] == 5
    mapping = prev_data["inferred_mapping"]

    # Commit #1 -> inserts all 5 (including two legitimate same-day identical ₹350 Swiggy rows)
    commit1 = client.post(
        "/api/v1/uploads/commit",
        headers=headers,
        data={"account_id": account_id, "mapping_json": json.dumps(mapping)},
        files={"file": ("hdfc.csv", csv_content, "text/csv")},
    )
    assert commit1.status_code == 201, commit1.text
    c1 = commit1.json()
    assert c1["inserted_rows"] == 5
    assert c1["duplicate_rows"] == 0

    # Commit #2 (overlapping re-upload) -> skips all 5 as duplicates
    commit2 = client.post(
        "/api/v1/uploads/commit",
        headers=headers,
        data={"account_id": account_id, "mapping_json": json.dumps(mapping)},
        files={"file": ("hdfc.csv", csv_content, "text/csv")},
    )
    assert commit2.status_code == 201
    c2 = commit2.json()
    assert c2["inserted_rows"] == 0
    assert c2["duplicate_rows"] == 5

    # Account balance anchored from closing balance
    accounts = client.get("/api/v1/accounts", headers=headers).json()
    assert accounts["accounts"][0]["current_balance"] == "136801.00"

    # Search & verify types
    txs = client.get("/api/v1/transactions", headers=headers).json()
    assert txs["total"] == 5
    types = {t["txn_type"] for t in txs["items"]}
    assert {"income", "expense", "internal_transfer"}.issubset(types)

    # CSV export neutralizes formula injection
    export_res = client.get("/api/v1/transactions/export", headers=headers)
    assert export_res.status_code == 200
    assert "'=HYPERLINK" in export_res.text


def test_category_override_with_merchant_rule_propagation(client: TestClient) -> None:
    headers = _auth_headers(client, email="rules@example.com")
    acc_id = client.post(
        "/api/v1/accounts",
        headers=headers,
        json={"name": "ICICI", "account_type": "savings", "current_balance": "10000.00"},
    ).json()["id"]

    csv_content = (
        "Date,Description,Amount\n"
        "2026-11-01,INDIE ARTISAN ROASTERY,-320.00\n"
        "2026-11-08,INDIE ARTISAN ROASTERY,-410.00\n"
    ).encode("utf-8")

    mapping = {"date_col": "Date", "description_col": "Description", "amount_col": "Amount"}
    client.post(
        "/api/v1/uploads/commit",
        headers=headers,
        data={"account_id": acc_id, "mapping_json": json.dumps(mapping)},
        files={"file": ("generic.csv", csv_content, "text/csv")},
    )

    cats = {c["slug"]: c["id"] for c in client.get("/api/v1/categories", headers=headers).json()}
    tx_list = client.get("/api/v1/transactions", headers=headers).json()
    assert tx_list["total"] == 2
    first_id = tx_list["items"][0]["id"]

    # Override category + apply to all matching merchant rows
    patch_res = client.patch(
        f"/api/v1/transactions/{first_id}",
        headers=headers,
        json={"category_id": cats["food-dining"], "apply_to_merchant": True},
    )
    assert patch_res.status_code == 200
    assert patch_res.json()["updated_similar_count"] == 1

    # Re-fetch and confirm both transactions now belong to Food & Dining
    refreshed = client.get("/api/v1/transactions", headers=headers).json()
    assert all(t["category"]["slug"] == "food-dining" for t in refreshed["items"])


def test_demo_seeder_is_isolated_from_real_data(client: TestClient) -> None:
    headers = _auth_headers(client, email="demo_seed@example.com")

    seed_res = client.post("/api/v1/workspace/seed-demo", headers=headers)
    assert seed_res.status_code == 200, seed_res.text
    seed_data = seed_res.json()
    assert seed_data["accounts_created"] == 2
    assert seed_data["transactions_created"] > 200
    assert seed_data["active_data_mode"] == "demo"

    demo_txs = client.get("/api/v1/transactions", headers=headers).json()
    assert demo_txs["total"] == seed_data["transactions_created"]

    # Switch back to real mode -> zero transactions
    client.post("/api/v1/workspace/mode", headers=headers, json={"mode": "real"})
    real_txs = client.get("/api/v1/transactions", headers=headers).json()
    assert real_txs["total"] == 0
