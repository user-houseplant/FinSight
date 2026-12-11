import json

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import get_current_user
from app.core.database import get_db
from app.models.intelligence import ForecastRun
from app.models.user import User
from app.services.forecasting_engine import (
    FORECAST_BENCHMARK_PATH,
    build_forecast_payload,
    generate_and_store_forecast,
)

router = APIRouter(prefix="/forecasts", tags=["forecasts"])


def _validate_horizon(horizon_days: int) -> int:
    if horizon_days not in {30, 60, 90, 180}:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="horizon_days must be one of 30, 60, 90, or 180",
        )
    return horizon_days


@router.post("/generate")
def generate_forecast(
    horizon_days: int = Query(default=90),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    _validate_horizon(horizon_days)
    return generate_and_store_forecast(db, current_user, horizon_days=horizon_days)


@router.get("/latest")
def get_latest_forecast(
    horizon_days: int = Query(default=90),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    _validate_horizon(horizon_days)
    is_demo = current_user.active_data_mode == "demo"
    run = db.scalar(
        select(ForecastRun)
        .where(
            ForecastRun.user_id == current_user.id,
            ForecastRun.is_demo == is_demo,
            ForecastRun.horizon_days == horizon_days,
        )
        .order_by(ForecastRun.created_at.desc())
    )
    if run is None:
        return generate_and_store_forecast(db, current_user, horizon_days=horizon_days)
    return build_forecast_payload(db, current_user, run)


@router.get("/benchmarks")
def get_forecast_benchmarks(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    global_report = None
    if FORECAST_BENCHMARK_PATH.exists():
        global_report = json.loads(FORECAST_BENCHMARK_PATH.read_text(encoding="utf-8"))

    is_demo = current_user.active_data_mode == "demo"
    latest_run = db.scalar(
        select(ForecastRun)
        .where(ForecastRun.user_id == current_user.id, ForecastRun.is_demo == is_demo)
        .order_by(ForecastRun.created_at.desc())
    )
    return {
        "global_benchmark": global_report,
        "workspace_backtest": latest_run.backtest_metrics_json if latest_run else None,
    }
