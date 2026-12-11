import json
from collections.abc import Generator
from decimal import Decimal
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event
from sqlalchemy.orm import Session, sessionmaker

from app.core.database import Base, get_db
from app.main import app
from app.services.forecasting_engine import FORECAST_BENCHMARK_PATH
from app.services.seed_categories import seed_system_categories


@pytest.fixture()
def client(tmp_path: Path) -> Generator[TestClient, None, None]:
    db_path = tmp_path / "test_phase6.db"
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


def _auth_headers(client: TestClient, email: str) -> dict[str, str]:
    res = client.post(
        "/api/v1/auth/register",
        json={
            "email": email,
            "password": "StrongPassword123!",
            "full_name": "Vikram Rao",
            "preferred_currency": "INR",
        },
    )
    assert res.status_code == 201
    return {"Authorization": f"Bearer {res.json()['access_token']}"}


def test_forecast_benchmark_artifact_hybrid_beats_moving_average() -> None:
    assert FORECAST_BENCHMARK_PATH.exists(), "Expected walk-forward forecast benchmark report"
    report = json.loads(FORECAST_BENCHMARK_PATH.read_text(encoding="utf-8"))
    by_name = {m["model_name"]: m for m in report["models"]}
    assert {
        "MovingAverageBaseline",
        "HoltWintersETS",
        "SARIMAX",
        "XGBoostDirect",
        "HybridRecurringXGBoost",
    }.issubset(by_name.keys())

    assert (
        by_name["HybridRecurringXGBoost"]["daily_expense_mae"]
        < by_name["MovingAverageBaseline"]["daily_expense_mae"]
    )
    assert (
        by_name["HybridRecurringXGBoost"]["balance_30d_mae"]
        < by_name["MovingAverageBaseline"]["balance_30d_mae"]
    )


def test_forecast_horizons_and_reconciliation_on_demo_data(client: TestClient) -> None:
    headers = _auth_headers(client, "phase6_demo@example.com")
    client.post("/api/v1/workspace/seed-demo", headers=headers)

    for horizon in (30, 60, 90, 180):
        res = client.post(f"/api/v1/forecasts/generate?horizon_days={horizon}", headers=headers)
        assert res.status_code == 200, res.text
        data = res.json()
        assert data["horizon_days"] == horizon
        assert data["selected_model"] == "HybridRecurringXGBoost"
        assert len(data["points"]) == horizon
        assert len(data["historical_tail"]) > 0
        assert data["backtest_info"]["is_cold_start"] is False
        assert len(data["backtest_info"]["models"]) >= 3

        # Confidence bounds & recurring+variable expense reconciliation
        for pt in data["points"]:
            bal = Decimal(str(pt["pred_balance"]))
            lo = Decimal(str(pt["balance_lower_80"]))
            hi = Decimal(str(pt["balance_upper_80"]))
            assert lo <= bal <= hi
            tot_exp = Decimal(str(pt["pred_expense"]))
            rec_exp = Decimal(str(pt["recurring_expense"]))
            var_exp = Decimal(str(pt["variable_expense"]))
            assert abs(tot_exp - (rec_exp + var_exp)) <= Decimal("0.02")


def test_cold_start_guardrail_and_deficit_detection(client: TestClient) -> None:
    headers = _auth_headers(client, "phase6_deficit@example.com")
    acc_id = client.post(
        "/api/v1/accounts",
        headers=headers,
        json={"name": "Low Buffer Checking", "account_type": "checking", "current_balance": "5000.00"},
    ).json()["id"]

    # 3 months where expenses > income so recurring detector catches rent & salary, and balance dips < 0
    csv_content = (
        "Date,Narration,Withdrawal Amt.,Deposit Amt.\n"
        "01/09/2026,NEFT CR-HDFC0009911-ACME-SALARY,,25000.00\n"
        "05/09/2026,NEFT-ICIC0000451-LANDLORD RENT,30000.00,\n"
        "01/10/2026,NEFT CR-HDFC0009911-ACME-SALARY,,25000.00\n"
        "05/10/2026,NEFT-ICIC0000451-LANDLORD RENT,30000.00,\n"
        "01/11/2026,NEFT CR-HDFC0009911-ACME-SALARY,,25000.00\n"
        "05/11/2026,NEFT-ICIC0000451-LANDLORD RENT,30000.00,\n"
    ).encode("utf-8")
    mapping = {
        "date_col": "Date",
        "description_col": "Narration",
        "debit_col": "Withdrawal Amt.",
        "credit_col": "Deposit Amt.",
    }
    client.post(
        "/api/v1/uploads/commit",
        headers=headers,
        data={"account_id": acc_id, "mapping_json": json.dumps(mapping)},
        files={"file": ("deficit.csv", csv_content, "text/csv")},
    )

    # Restore starting balance to 5000 (commit didn't overwrite since no balance column)
    fc = client.post("/api/v1/forecasts/generate?horizon_days=90", headers=headers)
    assert fc.status_code == 200
    fc_data = fc.json()
    assert len(fc_data["deficit_periods"]) >= 1
    assert Decimal(str(fc_data["min_projected_balance"])) < Decimal("0.00")

    # Now test short <45-day cold start
    headers2 = _auth_headers(client, "phase6_cold@example.com")
    acc2 = client.post(
        "/api/v1/accounts",
        headers=headers2,
        json={"name": "New Acc", "account_type": "savings", "current_balance": "20000.00"},
    ).json()["id"]
    short_csv = (
        "Date,Description,Amount\n"
        "2026-11-01,SWIGGY,-400.00\n"
        "2026-11-05,UBER,-250.00\n"
    ).encode("utf-8")
    client.post(
        "/api/v1/uploads/commit",
        headers=headers2,
        data={"account_id": acc2, "mapping_json": json.dumps({"date_col": "Date", "description_col": "Description", "amount_col": "Amount"})},
        files={"file": ("short.csv", short_csv, "text/csv")},
    )
    cold_fc = client.get("/api/v1/forecasts/latest?horizon_days=30", headers=headers2).json()
    assert cold_fc["selected_model"] == "ColdStartHybridBaseline"
    assert cold_fc["backtest_info"]["is_cold_start"] is True
