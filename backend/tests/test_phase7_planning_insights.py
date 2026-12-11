from collections.abc import Generator
from decimal import Decimal
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event
from sqlalchemy.orm import Session, sessionmaker

from app.core.database import Base, get_db
from app.main import app
from app.services.seed_categories import seed_system_categories


@pytest.fixture()
def client(tmp_path: Path) -> Generator[TestClient, None, None]:
    db_path = tmp_path / "test_phase7.db"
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


def _auth_headers(client: TestClient, email: str = "phase7@example.com") -> dict[str, str]:
    res = client.post(
        "/api/v1/auth/register",
        json={
            "email": email,
            "password": "StrongPassword123!",
            "full_name": "Neha Kulkarni",
            "preferred_currency": "INR",
        },
    )
    assert res.status_code == 201
    return {"Authorization": f"Bearer {res.json()['access_token']}"}


def test_security_headers_present(client: TestClient) -> None:
    res = client.get("/health")
    assert res.status_code == 200
    assert res.headers.get("x-content-type-options") == "nosniff"
    assert res.headers.get("x-frame-options") == "DENY"


def test_goals_and_what_if_simulator_scenarios(client: TestClient) -> None:
    headers = _auth_headers(client)
    client.post("/api/v1/workspace/seed-demo", headers=headers)
    client.post("/api/v1/recurring/detect", headers=headers)

    # Demo seeder includes 2 goals; add a ₹1,00,000 goal
    create_goal = client.post(
        "/api/v1/goals",
        headers=headers,
        json={
            "name": "Emergency Buffer Extra",
            "target_amount": "100000.00",
            "current_amount": "10000.00",
            "monthly_contribution": "15000.00",
            "priority": 1,
        },
    )
    assert create_goal.status_code == 201
    goal = create_goal.json()
    assert Decimal(goal["remaining_amount"]) == Decimal("90000.00")
    assert goal["estimated_months_to_goal"] == 6.0

    # Baseline simulation vs ₹50,000 purchase
    sim_purchase = client.post(
        "/api/v1/simulations/run",
        headers=headers,
        json={
            "name": "Buy ₹50,000 Laptop",
            "horizon_months": 6,
            "one_time_purchase_amount": "50000.00",
            "one_time_purchase_month": 1,
            "safety_buffer_amount": "25000.00",
        },
    )
    assert sim_purchase.status_code == 200
    p_data = sim_purchase.json()
    assert len(p_data["series"]) == 6
    assert p_data["affordability_verdict"] == "affordable"

    # Unaffordable purchase (₹5,00,000) drives balance negative
    sim_huge = client.post(
        "/api/v1/simulations/run",
        headers=headers,
        json={
            "horizon_months": 6,
            "one_time_purchase_amount": "500000.00",
            "one_time_purchase_month": 1,
        },
    )
    assert sim_huge.json()["affordability_verdict"] == "unaffordable"

    # +10% expense shock reduces simulated monthly savings vs baseline
    sim_shock = client.post(
        "/api/v1/simulations/run",
        headers=headers,
        json={"horizon_months": 6, "expense_shock_pct": 10.0},
    )
    assert Decimal(sim_shock.json()["simulated_monthly_savings"]) < Decimal(
        sim_shock.json()["baseline_monthly_savings"]
    )

    # Discretionary cut + cancelling Netflix boosts savings & accelerates goal
    recs = client.get("/api/v1/recurring", headers=headers).json()["items"]
    netflix_ids = [r["id"] for r in recs if r["title"] == "Netflix"]
    sim_save = client.post(
        "/api/v1/simulations",
        headers=headers,
        json={
            "name": "Cut Discretionary 25% + Cancel Netflix",
            "horizon_months": 6,
            "discretionary_cut_pct": 25.0,
            "cancelled_recurring_ids": netflix_ids,
        },
    )
    assert sim_save.status_code == 201
    saved_list = client.get("/api/v1/simulations", headers=headers).json()
    assert len(saved_list) == 1
    assert saved_list[0]["name"] == "Cut Discretionary 25% + Cancel Netflix"


def test_explainable_insights_evidence_and_dismiss(client: TestClient) -> None:
    headers = _auth_headers(client, "phase7_insights@example.com")
    client.post("/api/v1/workspace/seed-demo", headers=headers)

    insights_res = client.get("/api/v1/insights", headers=headers)
    assert insights_res.status_code == 200
    insights = insights_res.json()
    assert len(insights) >= 3

    types = {ins["insight_type"] for ins in insights}
    assert "recurring_commitment_share" in types
    assert "recurring_price_hike" in types
    assert "goal_velocity" in types

    # Every insight carries audit-ready evidence_json
    for ins in insights:
        assert isinstance(ins["evidence_json"], dict)
        assert len(ins["evidence_json"]) >= 2

    # Dismissing an insight hides it from active list
    first_id = insights[0]["id"]
    dis_res = client.patch(f"/api/v1/insights/{first_id}/dismiss", headers=headers)
    assert dis_res.status_code == 204
    after = client.get("/api/v1/insights", headers=headers).json()
    assert all(item["id"] != first_id for item in after)
