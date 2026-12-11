import json
from collections.abc import Generator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event
from sqlalchemy.orm import Session, sessionmaker

from app.core.database import Base, get_db
from app.main import app
from app.services.ml_categorizer import load_benchmark_report, predict_category_ml
from app.services.seed_categories import seed_system_categories


@pytest.fixture()
def client(tmp_path: Path) -> Generator[TestClient, None, None]:
    db_path = tmp_path / "test_phase4.db"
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


def _auth_headers(client: TestClient, email: str = "phase4@example.com") -> dict[str, str]:
    res = client.post(
        "/api/v1/auth/register",
        json={
            "email": email,
            "password": "StrongPassword123!",
            "full_name": "Ananya Iyer",
            "preferred_currency": "INR",
        },
    )
    assert res.status_code == 201
    return {"Authorization": f"Bearer {res.json()['access_token']}"}


def test_benchmark_report_and_unseen_merchant_ml_prediction() -> None:
    report = load_benchmark_report()
    assert report is not None, "Expected trained benchmark report artifact"
    assert len(report["models"]) == 5
    assert report["winning_model"] in {
        "LogisticRegression",
        "CalibratedLinearSVC",
        "RandomForest",
        "XGBoost",
    }
    assert report["tabular_shap_mean_abs"]

    # Unseen restaurant / pharmacy / telecom / loan strings not in canonical dictionary
    pred_pharma = predict_category_ml(
        raw_description="UPI/998877665544/WELLNESS CHEMIST MEDICAL STORE",
        clean_description="WELLNESS CHEMIST MEDICAL STORE",
        direction="debit",
        amount=640.0,
        day_of_month=12,
    )
    assert pred_pharma is not None
    assert pred_pharma.category_slug == "healthcare"
    assert pred_pharma.confidence > 0.45
    assert len(pred_pharma.top_factors) >= 1

    pred_food = predict_category_ml(
        raw_description="POS 4111XXXX8899 ARTISAN PIZZA BISTRO BLR",
        clean_description="ARTISAN PIZZA BISTRO",
        direction="debit",
        amount=820.0,
        day_of_month=18,
    )
    assert pred_food is not None
    assert pred_food.category_slug == "food-dining"


def test_ml_report_endpoint_and_reclassify_flow(client: TestClient) -> None:
    headers = _auth_headers(client)
    acc_id = client.post(
        "/api/v1/accounts",
        headers=headers,
        json={"name": "Axis Savings", "account_type": "savings", "current_balance": "40000.00"},
    ).json()["id"]

    # Upload an unseen merchant string that isn't in canonical dictionary
    csv_content = (
        "Date,Description,Amount\n"
        "2026-11-12,UPI/812345678901/MEDPLUS CHEMIST PHARMACY,-780.00\n"
        "2026-11-15,POS 4111XXXX1234 ARTISAN SOURDOUGH BAKERY,-450.00\n"
    ).encode("utf-8")
    mapping = {"date_col": "Date", "description_col": "Description", "amount_col": "Amount"}
    commit = client.post(
        "/api/v1/uploads/commit",
        headers=headers,
        data={"account_id": acc_id, "mapping_json": json.dumps(mapping)},
        files={"file": ("unseen.csv", csv_content, "text/csv")},
    )
    assert commit.status_code == 201

    txs = client.get("/api/v1/transactions", headers=headers).json()["items"]
    assert len(txs) == 2
    by_desc = {t["clean_description"]: t for t in txs}
    assert by_desc["MEDPLUS CHEMIST PHARMACY"]["category"]["slug"] == "healthcare"
    assert by_desc["MEDPLUS CHEMIST PHARMACY"]["metadata_json"]["top_factors"]

    # Override one transaction with apply_to_merchant=True and check feedback stats
    cats = {c["slug"]: c["id"] for c in client.get("/api/v1/categories", headers=headers).json()}
    first_id = txs[0]["id"]
    client.patch(
        f"/api/v1/transactions/{first_id}",
        headers=headers,
        json={"category_id": cats["groceries"], "apply_to_merchant": True},
    )

    report_res = client.get("/api/v1/ml/categorization-report", headers=headers)
    assert report_res.status_code == 200
    data = report_res.json()
    assert data["benchmark"]["winning_model"]
    assert data["workspace_feedback"]["user_overridden_count"] == 1
    assert data["workspace_feedback"]["learned_merchant_rules"] == 1

    # Reclassify unverified preserves manual override and re-scores unverified
    reclass = client.post("/api/v1/transactions/reclassify-unverified", headers=headers)
    assert reclass.status_code == 200
    assert reclass.json()["reclassified_count"] == 1
