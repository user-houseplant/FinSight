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
from app.services.seed_categories import seed_system_categories


@pytest.fixture()
def client(tmp_path: Path) -> Generator[TestClient, None, None]:
    db_path = tmp_path / "test_phase3.db"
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
            "full_name": "Rohan Kapoor",
            "preferred_currency": "INR",
        },
    )
    assert res.status_code == 201
    return {"Authorization": f"Bearer {res.json()['access_token']}"}


def test_analytics_exact_reconciliation_with_transfers_and_refunds(client: TestClient) -> None:
    headers = _auth_headers(client, "reconcile@example.com")
    acc_id = client.post(
        "/api/v1/accounts",
        headers=headers,
        json={"name": "HDFC Primary", "account_type": "savings", "current_balance": "50000.00"},
    ).json()["id"]

    # Month 1 (Oct): Income 100,000; Rent 20,000 (essential/fixed); Swiggy 2,000 (discretionary/var);
    #               CC Transfer 15,000 (excluded!)
    # Month 2 (Nov): Income 100,000; Rent 20,000; Swiggy 4,000; Zomato Refund 500 -> Net Exp = 23,500
    csv_content = (
        "Date,Narration,Withdrawal Amt.,Deposit Amt.\n"
        "01/10/2026,NEFT CR-HDFC0009911-ACME CORP-SALARY,,100000.00\n"
        "03/10/2026,NEFT-ICIC0000451-LANDLORD RENT,20000.00,\n"
        "10/10/2026,UPI/111222333444/SWIGGY/swiggy@okaxis,2000.00,\n"
        "20/10/2026,HDFC BANK CREDIT CARD BILL PAYMENT,15000.00,\n"
        "01/11/2026,NEFT CR-HDFC0009911-ACME CORP-SALARY,,100000.00\n"
        "03/11/2026,NEFT-ICIC0000451-LANDLORD RENT,20000.00,\n"
        "12/11/2026,UPI/555666777888/SWIGGY/swiggy@okaxis,4000.00,\n"
        "15/11/2026,ZOMATO ORDER REFUND CREDIT,,500.00\n"
    ).encode("utf-8")

    mapping = {
        "date_col": "Date",
        "description_col": "Narration",
        "debit_col": "Withdrawal Amt.",
        "credit_col": "Deposit Amt.",
    }
    commit = client.post(
        "/api/v1/uploads/commit",
        headers=headers,
        data={"account_id": acc_id, "mapping_json": json.dumps(mapping)},
        files={"file": ("ledger.csv", csv_content, "text/csv")},
    )
    assert commit.status_code == 201
    assert commit.json()["inserted_rows"] == 8

    summary = client.get("/api/v1/analytics/summary?months=12", headers=headers).json()
    assert Decimal(summary["total_income"]) == Decimal("200000.00")
    assert Decimal(summary["gross_expense"]) == Decimal("46000.00")
    assert Decimal(summary["total_refunds"]) == Decimal("500.00")
    assert Decimal(summary["total_expense"]) == Decimal("45500.00")
    assert Decimal(summary["net_savings"]) == Decimal("154500.00")
    assert summary["savings_rate_pct"] == 77.2 or summary["savings_rate_pct"] == 77.3
    assert summary["excluded_transfer_count"] == 1
    assert Decimal(summary["current_month_expense"]) == Decimal("23500.00")
    assert Decimal(summary["previous_month_expense"]) == Decimal("22000.00")
    assert summary["expense_mom_pct"] == 6.8

    # Monthly series reconciles exactly with summary
    series = client.get("/api/v1/analytics/cashflow-series?months=12", headers=headers).json()
    assert len(series) == 2
    assert sum(Decimal(p["income"]) for p in series) == Decimal(summary["total_income"])
    assert sum(Decimal(p["expense"]) for p in series) == Decimal(summary["total_expense"])

    # Splits reconcile exactly to gross expense
    splits = client.get("/api/v1/analytics/splits?months=12", headers=headers).json()
    assert Decimal(splits["essential_amount"]) + Decimal(splits["discretionary_amount"]) == Decimal("46000.00")
    assert Decimal(splits["fixed_amount"]) + Decimal(splits["variable_amount"]) == Decimal("46000.00")
    assert Decimal(splits["fixed_amount"]) == Decimal("40000.00")
    assert Decimal(splits["variable_amount"]) == Decimal("6000.00")

    # Merchants Pareto
    merchants = client.get("/api/v1/analytics/merchants?months=12", headers=headers).json()
    assert merchants[0]["canonical_name"] == "Rent Payment"
    assert merchants[-1]["cumulative_share_pct"] == 100.0


def test_demo_workspace_analytics_populated_and_isolated(client: TestClient) -> None:
    headers = _auth_headers(client, "demo_analytics@example.com")
    client.post("/api/v1/workspace/seed-demo", headers=headers)

    demo_summary = client.get("/api/v1/analytics/summary?months=12", headers=headers).json()
    assert Decimal(demo_summary["total_income"]) > Decimal("1000000.00")
    assert len(demo_summary["highlights"]) >= 2

    demo_cats = client.get("/api/v1/analytics/categories?months=12", headers=headers).json()
    assert len(demo_cats) >= 5

    # Switching back to real mode yields empty zeroed analytics
    client.post("/api/v1/workspace/mode", headers=headers, json={"mode": "real"})
    real_summary = client.get("/api/v1/analytics/summary?months=12", headers=headers).json()
    assert Decimal(real_summary["total_income"]) == Decimal("0.00")
    assert real_summary["transaction_count"] == 0
