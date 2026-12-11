import random
from collections.abc import Generator
from datetime import date, timedelta
from decimal import Decimal
from pathlib import Path
from types import SimpleNamespace
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event
from sqlalchemy.orm import Session, sessionmaker

from app.core.database import Base, get_db
from app.main import app
from app.services.recurring_detector import detect_candidates_from_transactions
from app.services.seed_categories import seed_system_categories


@pytest.fixture()
def client(tmp_path: Path) -> Generator[TestClient, None, None]:
    db_path = tmp_path / "test_phase5.db"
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


def _make_tx(
    merchant_key: str,
    title: str,
    txn_date: date,
    amount: Decimal,
    direction: str = "debit",
    txn_type: str = "expense",
    cat_slug: str = "subscriptions",
):
    return SimpleNamespace(
        id=uuid4(),
        merchant_id=merchant_key,
        merchant=SimpleNamespace(canonical_name=title),
        category=SimpleNamespace(slug=cat_slug),
        clean_description=title,
        txn_date=txn_date,
        amount=amount,
        direction=direction,
        txn_type=txn_type,
    )


def test_recurring_detector_benchmark_precision_recall_and_cadence() -> None:
    rng = random.Random(99)
    txs = []
    start = date(2026, 1, 1)

    # Ground-truth recurring merchants
    expected_cadences = {
        "m_salary": "monthly",
        "m_rent": "monthly",
        "m_netflix": "monthly",
        "m_bescom": "monthly",
        "m_milk": "weekly",
        "m_ins": "quarterly",
    }

    for mo in range(1, 12):
        txs.append(_make_tx("m_salary", "Employer Payroll", date(2026, mo, 1), Decimal("115000.00"), "credit", "income", "salary-income"))
        txs.append(_make_tx("m_rent", "Landlord Rent", date(2026, mo, 3), Decimal("28000.00"), "debit", "expense", "rent-housing"))
        nf_amt = Decimal("649.00") if mo >= 9 else Decimal("499.00")
        txs.append(_make_tx("m_netflix", "Netflix", date(2026, mo, 14), nf_amt, "debit", "expense", "subscriptions"))
        elec_amt = Decimal(str(1500 + rng.randint(-150, 220)))
        txs.append(_make_tx("m_bescom", "BESCOM Electricity", date(2026, mo, 10), elec_amt, "debit", "expense", "utilities"))

    for wk in range(12):
        txs.append(_make_tx("m_milk", "Daily Dairy Box", start + timedelta(days=wk * 7), Decimal("350.00"), "debit", "expense", "groceries"))

    for q in range(4):
        txs.append(_make_tx("m_ins", "Term Insurance", start + timedelta(days=q * 90), Decimal("4500.00"), "debit", "expense", "emi-loans"))

    # Irregular high-frequency noise (must NOT trigger false positives)
    for _ in range(45):
        d = start + timedelta(days=rng.randint(0, 300))
        txs.append(_make_tx("m_swiggy", "Swiggy", d, Decimal(str(rng.randint(180, 920))), "debit", "expense", "food-dining"))
    for _ in range(30):
        d = start + timedelta(days=rng.randint(0, 300))
        txs.append(_make_tx("m_uber", "Uber", d, Decimal(str(rng.randint(140, 680))), "debit", "expense", "transport-travel"))

    txs.sort(key=lambda t: t.txn_date)
    detected = detect_candidates_from_transactions(txs, anchor_date=date(2026, 11, 20))
    detected_map = {str(c.merchant_id): c for c in detected}

    tp = len(set(detected_map.keys()) & set(expected_cadences.keys()))
    fp = len(set(detected_map.keys()) - set(expected_cadences.keys()))
    fn = len(set(expected_cadences.keys()) - set(detected_map.keys()))

    precision = tp / max(1, tp + fp)
    recall = tp / max(1, tp + fn)
    f1 = 2 * precision * recall / max(1e-9, precision + recall)

    assert precision >= 0.90, f"False positives detected: {set(detected_map) - set(expected_cadences)}"
    assert recall >= 0.90, f"Missed ground truth: {set(expected_cadences) - set(detected_map)}"
    assert f1 >= 0.90
    for mid, exp_cadence in expected_cadences.items():
        assert detected_map[mid].cadence == exp_cadence

    # Netflix price creep detected accurately (+30.1%)
    assert detected_map["m_netflix"].last_amount_change_pct == pytest.approx(30.1, abs=0.2)


def test_recurring_endpoints_with_demo_data_and_dismiss_flow(client: TestClient) -> None:
    reg = client.post(
        "/api/v1/auth/register",
        json={
            "email": "phase5@example.com",
            "password": "StrongPassword123!",
            "full_name": "Kabir Verma",
            "preferred_currency": "INR",
        },
    )
    headers = {"Authorization": f"Bearer {reg.json()['access_token']}"}

    client.post("/api/v1/workspace/seed-demo", headers=headers)

    detect_res = client.post("/api/v1/recurring/detect", headers=headers)
    assert detect_res.status_code == 200, detect_res.text
    data = detect_res.json()
    assert data["detection"]["detected_total"] >= 6
    assert data["summary"]["price_alert_count"] >= 1

    titles = {item["title"]: item for item in data["items"]}
    assert "Netflix" in titles
    assert titles["Netflix"]["last_amount_change_pct"] == pytest.approx(30.1, abs=0.2)
    assert "Rent Payment" in titles
    assert "Loan EMI" in titles

    # Confirm Netflix & dismiss Spotify
    netflix_id = titles["Netflix"]["id"]
    conf_res = client.patch(
        f"/api/v1/recurring/{netflix_id}",
        headers=headers,
        json={"status": "confirmed"},
    )
    assert conf_res.status_code == 200
    assert conf_res.json()["status"] == "confirmed"

    before_monthly = Decimal(data["summary"]["monthly_recurring_expense"])
    spotify_id = titles["Spotify"]["id"]
    dismiss_res = client.patch(
        f"/api/v1/recurring/{spotify_id}",
        headers=headers,
        json={"status": "dismissed"},
    )
    assert dismiss_res.status_code == 200

    after_list = client.get("/api/v1/recurring", headers=headers).json()
    after_monthly = Decimal(after_list["summary"]["monthly_recurring_expense"])
    assert after_monthly < before_monthly

    # Upcoming 30-day calendar returns chronologically sorted commitments
    upcoming = client.get("/api/v1/recurring/upcoming?days=30", headers=headers).json()
    assert len(upcoming) >= 5
    dates = [u["expected_date"] for u in upcoming]
    assert dates == sorted(dates)
