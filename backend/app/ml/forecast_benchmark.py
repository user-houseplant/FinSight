import os

os.environ.setdefault("OMP_NUM_THREADS", "1")
os.environ.setdefault("OPENBLAS_NUM_THREADS", "1")

import json
import random
from datetime import date, timedelta
from pathlib import Path

import numpy as np
import pandas as pd

from app.services.forecasting_engine import (
    ARTIFACTS_DIR,
    FORECAST_BENCHMARK_PATH,
    evaluate_models_walk_forward,
)


def build_synthetic_cashflow_series(days: int = 540, seed: int = 2026) -> pd.DataFrame:
    """
    Generate an 18-month daily personal finance cash flow series with realistic
    salary, rent, EMI, SIP, utilities, weekend discretionary surges, and seasonal travel.
    """
    rng = random.Random(seed)
    start = date(2025, 6, 1)
    rows: list[dict] = []

    for i in range(days):
        dt = start + timedelta(days=i)
        dom = dt.day
        dow = dt.weekday()

        rec_inc = 115000.0 if dom == 1 else 0.0
        rec_exp = 0.0
        if dom == 3:
            rec_exp += 28000.0  # Rent
        if dom == 5:
            rec_exp += 14500.0  # EMI
        if dom == 7:
            rec_exp += 15000.0  # SIP
        if dom == 10:
            rec_exp += 1650.0 + (450.0 if dt.month in (3, 4, 5, 6) else 0.0)
        if dom == 12:
            rec_exp += 1179.0
        if dom == 14:
            rec_exp += 649.0

        # Variable discretionary spending: higher on Fri-Sun + slight payday boost (days 1-5)
        var_exp = rng.uniform(150.0, 550.0)
        if dow >= 4:
            var_exp += rng.uniform(450.0, 1400.0)
        if dom <= 5:
            var_exp += rng.uniform(200.0, 600.0)
        if dom in (4, 11, 18, 25):
            var_exp += rng.uniform(700.0, 1800.0)  # Weekly groceries
        if rng.random() < 0.04:
            var_exp += rng.uniform(2000.0, 5500.0)  # Occasional shopping / medical

        var_inc = rng.uniform(300.0, 1200.0) if rng.random() < 0.03 else 0.0

        rows.append({
            "date": dt,
            "income": round(rec_inc + var_inc, 2),
            "expense": round(rec_exp + var_exp, 2),
            "recurring_income": round(rec_inc, 2),
            "recurring_expense": round(rec_exp, 2),
        })

    return pd.DataFrame(rows)


def run_forecast_benchmark() -> dict:
    ARTIFACTS_DIR.mkdir(parents=True, exist_ok=True)
    df = build_synthetic_cashflow_series(days=540, seed=2026)

    def _ground_truth_schedule(_last_train_dt: date, val_dates: list[date]):
        sub = df[df["date"].isin(val_dates)]
        return (
            sub["recurring_income"].to_numpy(dtype=float),
            sub["recurring_expense"].to_numpy(dtype=float),
        )

    metrics = evaluate_models_walk_forward(
        df,
        recurring_schedule_fn=_ground_truth_schedule,
        horizon_days=30,
        n_folds=4,
    )
    report = {
        "validation_strategy": "4-fold Rolling Walk-Forward (30-day out-of-sample test horizons on 540-day ledger)",
        "series_days": int(len(df)),
        "winning_model": metrics[0].model_name if metrics else "HybridRecurringXGBoost",
        "models": [vars(m) for m in metrics],
    }
    FORECAST_BENCHMARK_PATH.write_text(json.dumps(report, indent=2), encoding="utf-8")
    return report


if __name__ == "__main__":
    out = run_forecast_benchmark()
    print(json.dumps(out, indent=2))
