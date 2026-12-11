import os

os.environ.setdefault("OMP_NUM_THREADS", "1")
os.environ.setdefault("OPENBLAS_NUM_THREADS", "1")

import json
import math
import warnings
from dataclasses import dataclass
from datetime import date, timedelta
from decimal import Decimal
from pathlib import Path

import numpy as np
import pandas as pd
from sqlalchemy import select
from sqlalchemy.orm import Session
from statsmodels.tsa.holtwinters import ExponentialSmoothing
from statsmodels.tsa.statespace.sarimax import SARIMAX
from xgboost import XGBRegressor

from app.models.intelligence import ForecastPoint, ForecastRun
from app.models.ledger import RecurringGroup, Transaction
from app.models.user import Account, User
from app.services.recurring_detector import advance_date_by_cadence, sync_recurring_groups

ARTIFACTS_DIR = Path(__file__).resolve().parent.parent / "ml" / "artifacts"
FORECAST_BENCHMARK_PATH = ARTIFACTS_DIR / "forecast_benchmark.json"


@dataclass
class BacktestMetric:
    model_name: str
    daily_expense_mae: float
    daily_expense_rmse: float
    weekly_expense_smape: float
    balance_30d_mae: float


def _calendar_features(dt: date) -> list[float]:
    dow = dt.weekday()
    dom = dt.day
    return [
        math.sin(2 * math.pi * dow / 7.0),
        math.cos(2 * math.pi * dow / 7.0),
        math.sin(2 * math.pi * dom / 31.0),
        math.cos(2 * math.pi * dom / 31.0),
        1.0 if dow >= 5 else 0.0,
        1.0 if dom <= 5 else 0.0,
        1.0 if dom >= 26 else 0.0,
    ]


def _build_xgb_training_matrix(dates: list[date], values: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    n = len(values)
    X_rows: list[list[float]] = []
    y_rows: list[float] = []
    start_idx = min(28, max(7, n // 4))
    for i in range(start_idx, n):
        lag_7 = float(values[i - 7]) if i >= 7 else float(np.mean(values[:i]))
        lag_14 = float(values[i - 14]) if i >= 14 else lag_7
        lag_28 = float(values[i - 28]) if i >= 28 else lag_14
        roll_7 = float(np.mean(values[max(0, i - 7) : i]))
        roll_28 = float(np.mean(values[max(0, i - 28) : i]))
        X_rows.append(_calendar_features(dates[i]) + [lag_7, lag_14, lag_28, roll_7, roll_28])
        y_rows.append(float(values[i]))
    return np.asarray(X_rows, dtype=float), np.asarray(y_rows, dtype=float)


def _predict_xgb_recursive(
    train_dates: list[date],
    train_values: np.ndarray,
    future_dates: list[date],
) -> np.ndarray:
    if len(train_values) < 21:
        mean_val = float(np.mean(train_values)) if len(train_values) else 0.0
        return np.full(len(future_dates), max(0.0, mean_val), dtype=float)

    X_tr, y_tr = _build_xgb_training_matrix(train_dates, train_values)
    if len(X_tr) < 10:
        mean_val = float(np.mean(train_values))
        return np.full(len(future_dates), max(0.0, mean_val), dtype=float)

    model = XGBRegressor(
        n_estimators=65,
        max_depth=3,
        learning_rate=0.08,
        subsample=0.85,
        colsample_bytree=0.85,
        random_state=42,
        n_jobs=1,
    )
    model.fit(X_tr, y_tr)

    history = list(train_values.astype(float))
    preds: list[float] = []
    for dt in future_dates:
        idx = len(history)
        lag_7 = history[idx - 7] if idx >= 7 else float(np.mean(history))
        lag_14 = history[idx - 14] if idx >= 14 else lag_7
        lag_28 = history[idx - 28] if idx >= 28 else lag_14
        roll_7 = float(np.mean(history[max(0, idx - 7) : idx]))
        roll_28 = float(np.mean(history[max(0, idx - 28) : idx]))
        feat = np.asarray([_calendar_features(dt) + [lag_7, lag_14, lag_28, roll_7, roll_28]], dtype=float)
        pred = max(0.0, float(model.predict(feat)[0]))
        preds.append(pred)
        history.append(pred)

    return np.asarray(preds, dtype=float)


def _predict_moving_average(values: np.ndarray, horizon: int, window: int = 30) -> np.ndarray:
    tail = values[-min(len(values), window) :]
    mean_val = max(0.0, float(np.mean(tail))) if len(tail) else 0.0
    return np.full(horizon, mean_val, dtype=float)


def _predict_ets(values: np.ndarray, horizon: int) -> np.ndarray:
    if len(values) < 21 or float(np.std(values)) < 1e-6:
        return _predict_moving_average(values, horizon)
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            fit = ExponentialSmoothing(
                values,
                trend=None,
                seasonal="add",
                seasonal_periods=7,
                initialization_method="estimated",
            ).fit(optimized=True)
            fc = np.asarray(fit.forecast(horizon), dtype=float)
            return np.clip(fc, 0.0, None)
    except Exception:
        return _predict_moving_average(values, horizon)


def _predict_sarimax(
    train_dates: list[date],
    values: np.ndarray,
    future_dates: list[date],
) -> np.ndarray:
    if len(values) < 42 or float(np.std(values)) < 1e-6:
        return _predict_ets(values, len(future_dates))

    exog_tr = np.asarray([[1.0 if d.day <= 5 else 0.0, 1.0 if d.weekday() >= 5 else 0.0] for d in train_dates])
    exog_fu = np.asarray([[1.0 if d.day <= 5 else 0.0, 1.0 if d.weekday() >= 5 else 0.0] for d in future_dates])
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            model = SARIMAX(
                values,
                exog=exog_tr,
                order=(1, 0, 1),
                seasonal_order=(1, 0, 0, 7),
                enforce_stationarity=False,
                enforce_invertibility=False,
            ).fit(disp=False, maxiter=40)
            fc = np.asarray(model.forecast(steps=len(future_dates), exog=exog_fu), dtype=float)
            return np.clip(fc, 0.0, None)
    except Exception:
        return _predict_ets(values, len(future_dates))


def _project_recurring_series(
    groups: list[dict],
    future_dates: list[date],
) -> tuple[np.ndarray, np.ndarray]:
    """
    Project confirmed/detected recurring schedules onto exact calendar dates.
    Each group dict needs: direction, cadence, expected_amount, next_expected_date, preferred_day.
    """
    date_to_idx = {d: i for i, d in enumerate(future_dates)}
    rec_inc = np.zeros(len(future_dates), dtype=float)
    rec_exp = np.zeros(len(future_dates), dtype=float)
    if not future_dates:
        return rec_inc, rec_exp

    start_dt, end_dt = future_dates[0], future_dates[-1]
    for g in groups:
        dt: date | None = g.get("next_expected_date")
        if dt is None:
            continue
        cadence = g["cadence"]
        pref_day = g.get("preferred_day") or dt.day
        amt = float(g["expected_amount"])

        while dt < start_dt:
            dt = advance_date_by_cadence(dt, cadence, preferred_day=pref_day)
        while dt <= end_dt:
            if dt in date_to_idx:
                idx = date_to_idx[dt]
                if g["direction"] == "credit":
                    rec_inc[idx] += amt
                else:
                    rec_exp[idx] += amt
            dt = advance_date_by_cadence(dt, cadence, preferred_day=pref_day)

    return rec_inc, rec_exp


def evaluate_models_walk_forward(
    daily_df: pd.DataFrame,
    recurring_schedule_fn=None,
    horizon_days: int = 30,
    n_folds: int = 3,
) -> list[BacktestMetric]:
    """
    Evaluate 5 forecasting approaches using rolling walk-forward validation on 30-day windows.
    `daily_df` must contain columns: date, income, expense, recurring_income, recurring_expense.
    """
    total_len = len(daily_df)
    if total_len < horizon_days * (n_folds + 1) + 28:
        n_folds = max(1, (total_len - 45) // horizon_days)

    dates = list(daily_df["date"])
    inc_all = daily_df["income"].to_numpy(dtype=float)
    exp_all = daily_df["expense"].to_numpy(dtype=float)
    var_exp_all = np.maximum(0.0, exp_all - daily_df["recurring_expense"].to_numpy(dtype=float))
    var_inc_all = np.maximum(0.0, inc_all - daily_df["recurring_income"].to_numpy(dtype=float))

    model_names = [
        "MovingAverageBaseline",
        "HoltWintersETS",
        "SARIMAX",
        "XGBoostDirect",
        "HybridRecurringXGBoost",
    ]
    accum: dict[str, dict[str, list[float]]] = {
        m: {"mae": [], "sq_err": [], "weekly_smape": [], "bal_err": []}
        for m in model_names
    }

    for fold in range(n_folds, 0, -1):
        val_end = total_len - (fold - 1) * horizon_days
        val_start = val_end - horizon_days
        if val_start < 45:
            continue

        tr_dates = dates[:val_start]
        va_dates = dates[val_start:val_end]
        y_inc_tr, y_inc_va = inc_all[:val_start], inc_all[val_start:val_end]
        y_exp_tr, y_exp_va = exp_all[:val_start], exp_all[val_start:val_end]
        y_var_exp_tr = var_exp_all[:val_start]
        y_var_inc_tr = var_inc_all[:val_start]

        # Known recurring component for hybrid model (either ground-truth/detected schedule or actual recurring dates)
        if recurring_schedule_fn is not None:
            rec_inc_va, rec_exp_va = recurring_schedule_fn(tr_dates[-1], va_dates)
        else:
            rec_inc_va = daily_df["recurring_income"].to_numpy(dtype=float)[val_start:val_end]
            rec_exp_va = daily_df["recurring_expense"].to_numpy(dtype=float)[val_start:val_end]

        preds_by_model: dict[str, tuple[np.ndarray, np.ndarray]] = {
            "MovingAverageBaseline": (
                _predict_moving_average(y_inc_tr, horizon_days),
                _predict_moving_average(y_exp_tr, horizon_days),
            ),
            "HoltWintersETS": (
                _predict_ets(y_inc_tr, horizon_days),
                _predict_ets(y_exp_tr, horizon_days),
            ),
            "SARIMAX": (
                _predict_sarimax(tr_dates, y_inc_tr, va_dates),
                _predict_sarimax(tr_dates, y_exp_tr, va_dates),
            ),
            "XGBoostDirect": (
                _predict_xgb_recursive(tr_dates, y_inc_tr, va_dates),
                _predict_xgb_recursive(tr_dates, y_exp_tr, va_dates),
            ),
            "HybridRecurringXGBoost": (
                rec_inc_va + _predict_xgb_recursive(tr_dates, y_var_inc_tr, va_dates),
                rec_exp_va + _predict_xgb_recursive(tr_dates, y_var_exp_tr, va_dates),
            ),
        }

        actual_cum_net = np.cumsum(y_inc_va - y_exp_va)

        for name, (p_inc, p_exp) in preds_by_model.items():
            err = y_exp_va - p_exp
            accum[name]["mae"].extend(np.abs(err).tolist())
            accum[name]["sq_err"].extend((err**2).tolist())

            # Weekly expense sMAPE (4 weekly chunks per 30d window)
            for wk in range(0, horizon_days - 6, 7):
                act_w = float(np.sum(y_exp_va[wk : wk + 7]))
                prd_w = float(np.sum(p_exp[wk : wk + 7]))
                denom = abs(act_w) + abs(prd_w) + 1e-6
                accum[name]["weekly_smape"].append(200.0 * abs(act_w - prd_w) / denom)

            pred_cum_net = np.cumsum(p_inc - p_exp)
            accum[name]["bal_err"].extend(np.abs(actual_cum_net - pred_cum_net).tolist())

    metrics: list[BacktestMetric] = []
    for name in model_names:
        d = accum[name]
        if not d["mae"]:
            continue
        metrics.append(
            BacktestMetric(
                model_name=name,
                daily_expense_mae=round(float(np.mean(d["mae"])), 2),
                daily_expense_rmse=round(float(np.sqrt(np.mean(d["sq_err"]))), 2),
                weekly_expense_smape=round(float(np.mean(d["weekly_smape"])), 2),
                balance_30d_mae=round(float(np.mean(d["bal_err"])), 2),
            )
        )

    metrics.sort(key=lambda m: (m.balance_30d_mae, m.weekly_expense_smape))
    return metrics


def _build_user_daily_dataframe(
    txs: list[Transaction],
) -> pd.DataFrame:
    if not txs:
        return pd.DataFrame(columns=["date", "income", "expense", "recurring_income", "recurring_expense"])

    min_dt = min(t.txn_date for t in txs)
    max_dt = max(t.txn_date for t in txs)
    all_days = [min_dt + timedelta(days=i) for i in range((max_dt - min_dt).days + 1)]

    idx_map = {d: i for i, d in enumerate(all_days)}
    inc = np.zeros(len(all_days), dtype=float)
    gross_exp = np.zeros(len(all_days), dtype=float)
    refunds = np.zeros(len(all_days), dtype=float)
    rec_inc = np.zeros(len(all_days), dtype=float)
    rec_exp = np.zeros(len(all_days), dtype=float)

    for tx in txs:
        if tx.txn_type == "internal_transfer":
            continue
        pos = idx_map[tx.txn_date]
        amt = float(tx.amount)
        if tx.txn_type == "income":
            inc[pos] += amt
            if tx.recurring_group_id is not None:
                rec_inc[pos] += amt
        elif tx.txn_type == "refund":
            refunds[pos] += amt
        elif tx.txn_type == "expense":
            gross_exp[pos] += amt
            if tx.recurring_group_id is not None:
                rec_exp[pos] += amt

    net_exp = np.maximum(0.0, gross_exp - refunds)
    return pd.DataFrame({
        "date": all_days,
        "income": inc,
        "expense": net_exp,
        "recurring_income": rec_inc,
        "recurring_expense": np.minimum(net_exp, rec_exp),
    })


def generate_and_store_forecast(
    db: Session,
    user: User,
    horizon_days: int = 90,
) -> dict:
    """
    Generate a 30/60/90/180-day daily cash flow & balance projection for the user's active workspace,
    save it as a ForecastRun + ForecastPoint rows, and return the complete response payload.
    """
    is_demo = user.active_data_mode == "demo"

    # Ensure recurring commitments are detected before hybrid forecasting
    existing_rec = db.scalar(
        select(RecurringGroup.id).where(
            RecurringGroup.user_id == user.id,
            RecurringGroup.is_demo == is_demo,
        )
    )
    if existing_rec is None:
        sync_recurring_groups(db, user)

    txs = list(
        db.scalars(
            select(Transaction)
            .where(
                Transaction.user_id == user.id,
                Transaction.is_demo == is_demo,
                Transaction.txn_type != "internal_transfer",
            )
            .order_by(Transaction.txn_date.asc())
        ).all()
    )

    accounts = list(
        db.scalars(
            select(Account).where(Account.user_id == user.id, Account.is_demo == is_demo)
        ).all()
    )
    starting_balance = sum((acc.current_balance for acc in accounts), start=Decimal("0.00"))

    daily_df = _build_user_daily_dataframe(txs)
    if len(daily_df) == 0:
        anchor_date = date.today()
        future_dates = [anchor_date + timedelta(days=i + 1) for i in range(horizon_days)]
        run = ForecastRun(
            user_id=user.id,
            selected_model="NoHistory",
            horizon_days=horizon_days,
            backtest_metrics_json={"is_cold_start": True, "history_days": 0, "models": []},
            starting_balance=starting_balance,
            is_demo=is_demo,
        )
        db.add(run)
        db.flush()
        for dt in future_dates:
            db.add(
                ForecastPoint(
                    run_id=run.id,
                    target_date=dt,
                    pred_income=Decimal("0.00"),
                    pred_expense=Decimal("0.00"),
                    pred_net=Decimal("0.00"),
                    pred_balance=starting_balance,
                    balance_lower_80=starting_balance,
                    balance_upper_80=starting_balance,
                    recurring_expense=Decimal("0.00"),
                    variable_expense=Decimal("0.00"),
                )
            )
        db.commit()
        return build_forecast_payload(db, user, run)

    anchor_date = daily_df["date"].iloc[-1]
    history_days = len(daily_df)
    is_cold_start = history_days < 45

    rec_groups = list(
        db.scalars(
            select(RecurringGroup).where(
                RecurringGroup.user_id == user.id,
                RecurringGroup.is_demo == is_demo,
                RecurringGroup.status.in_(["detected", "confirmed"]),
            )
        ).all()
    )
    rec_dicts = [
        {
            "direction": g.direction,
            "cadence": g.cadence,
            "expected_amount": g.expected_amount,
            "next_expected_date": g.next_expected_date,
            "preferred_day": g.last_seen_date.day if g.last_seen_date else (g.next_expected_date.day if g.next_expected_date else 1),
        }
        for g in rec_groups
    ]

    future_dates = [anchor_date + timedelta(days=i + 1) for i in range(horizon_days)]
    rec_inc_fc, rec_exp_fc = _project_recurring_series(rec_dicts, future_dates)

    tr_dates = list(daily_df["date"])
    var_exp_hist = np.maximum(
        0.0,
        daily_df["expense"].to_numpy(dtype=float) - daily_df["recurring_expense"].to_numpy(dtype=float),
    )
    var_inc_hist = np.maximum(
        0.0,
        daily_df["income"].to_numpy(dtype=float) - daily_df["recurring_income"].to_numpy(dtype=float),
    )

    backtest_list: list[dict] = []
    if is_cold_start:
        selected_model = "ColdStartHybridBaseline"
        var_exp_fc = _predict_moving_average(var_exp_hist, horizon_days, window=max(7, history_days))
        var_inc_fc = _predict_moving_average(var_inc_hist, horizon_days, window=max(7, history_days))
        daily_sigma = max(250.0, float(np.std(daily_df["income"].to_numpy(dtype=float) - daily_df["expense"].to_numpy(dtype=float))))
    else:
        # Run user-level walk-forward benchmark if >= 90 days of history
        if history_days >= 90:
            bt_metrics = evaluate_models_walk_forward(daily_df, horizon_days=30, n_folds=2)
            backtest_list = [vars(m) for m in bt_metrics]

        selected_model = "HybridRecurringXGBoost"
        var_exp_fc = _predict_xgb_recursive(tr_dates, var_exp_hist, future_dates)
        var_inc_fc = _predict_moving_average(var_inc_hist, horizon_days, window=60)
        # Estimate residual volatility from non-recurring daily net cash flow
        daily_var_net = var_inc_hist - var_exp_hist
        daily_sigma = max(150.0, float(np.std(daily_var_net[-min(len(daily_var_net), 90) :])))

    total_inc_fc = rec_inc_fc + var_inc_fc
    total_exp_fc = rec_exp_fc + var_exp_fc

    run = ForecastRun(
        user_id=user.id,
        selected_model=selected_model,
        horizon_days=horizon_days,
        backtest_metrics_json={
            "is_cold_start": is_cold_start,
            "history_days": history_days,
            "daily_residual_sigma": round(daily_sigma, 2),
            "models": backtest_list,
        },
        training_start_date=daily_df["date"].iloc[0],
        training_end_date=anchor_date,
        starting_balance=starting_balance,
        is_demo=is_demo,
    )
    db.add(run)
    db.flush()

    running_bal = float(starting_balance)
    for step_idx, dt in enumerate(future_dates, start=1):
        p_inc = round(float(total_inc_fc[step_idx - 1]), 2)
        p_exp = round(float(total_exp_fc[step_idx - 1]), 2)
        p_rec_exp = round(float(rec_exp_fc[step_idx - 1]), 2)
        p_var_exp = round(float(var_exp_fc[step_idx - 1]), 2)
        p_net = round(p_inc - p_exp, 2)
        running_bal += p_net
        band = 1.28 * daily_sigma * math.sqrt(step_idx)

        db.add(
            ForecastPoint(
                run_id=run.id,
                target_date=dt,
                pred_income=Decimal(f"{p_inc:.2f}"),
                pred_expense=Decimal(f"{p_exp:.2f}"),
                pred_net=Decimal(f"{p_net:.2f}"),
                pred_balance=Decimal(f"{running_bal:.2f}"),
                balance_lower_80=Decimal(f"{(running_bal - band):.2f}"),
                balance_upper_80=Decimal(f"{(running_bal + band):.2f}"),
                recurring_expense=Decimal(f"{p_rec_exp:.2f}"),
                variable_expense=Decimal(f"{p_var_exp:.2f}"),
            )
        )

    db.commit()
    db.refresh(run)
    return build_forecast_payload(db, user, run)


def build_forecast_payload(db: Session, user: User, run: ForecastRun) -> dict:
    is_demo = user.active_data_mode == "demo"
    points = list(
        db.scalars(
            select(ForecastPoint)
            .where(ForecastPoint.run_id == run.id)
            .order_by(ForecastPoint.target_date.asc())
        ).all()
    )

    # Reconstruct trailing 60-day historical daily balance anchored at run.starting_balance
    txs = list(
        db.scalars(
            select(Transaction)
            .where(
                Transaction.user_id == user.id,
                Transaction.is_demo == is_demo,
                Transaction.txn_type != "internal_transfer",
            )
            .order_by(Transaction.txn_date.asc())
        ).all()
    )
    daily_df = _build_user_daily_dataframe(txs)
    historical_tail: list[dict] = []
    if len(daily_df) > 0:
        tail_df = daily_df.tail(min(60, len(daily_df))).copy()
        nets = (tail_df["income"] - tail_df["expense"]).to_numpy(dtype=float)
        # Walk backwards from starting_balance at the end of tail_df
        balances = np.zeros(len(tail_df), dtype=float)
        bal = float(run.starting_balance)
        for idx in range(len(tail_df) - 1, -1, -1):
            balances[idx] = bal
            bal -= float(nets[idx])
        for row_idx, (_, r) in enumerate(tail_df.iterrows()):
            historical_tail.append({
                "date": r["date"].isoformat(),
                "actual_income": round(float(r["income"]), 2),
                "actual_expense": round(float(r["expense"]), 2),
                "actual_balance": round(float(balances[row_idx]), 2),
            })

    # Detect monthly buckets & deficit periods
    monthly_summary: list[dict] = []
    month_buckets: dict[str, dict[str, Decimal]] = {}
    for pt in points:
        mk = f"{pt.target_date.year:04d}-{pt.target_date.month:02d}"
        if mk not in month_buckets:
            month_buckets[mk] = {
                "income": Decimal("0.00"),
                "recurring_expense": Decimal("0.00"),
                "variable_expense": Decimal("0.00"),
                "expense": Decimal("0.00"),
                "net": Decimal("0.00"),
            }
        b = month_buckets[mk]
        b["income"] += pt.pred_income
        b["recurring_expense"] += pt.recurring_expense
        b["variable_expense"] += pt.variable_expense
        b["expense"] += pt.pred_expense
        b["net"] += pt.pred_net

    deficit_periods: list[dict] = []
    for mk in sorted(month_buckets.keys()):
        b = month_buckets[mk]
        is_deficit = b["expense"] > b["income"]
        monthly_summary.append({
            "month_key": mk,
            "pred_income": b["income"],
            "pred_recurring_expense": b["recurring_expense"],
            "pred_variable_expense": b["variable_expense"],
            "pred_expense": b["expense"],
            "pred_net": b["net"],
            "is_deficit": is_deficit,
        })
        if is_deficit:
            deficit_periods.append({
                "period": mk,
                "reason": "Projected expenses exceed projected income",
                "shortfall": abs(b["net"]),
            })

    overdraft_days = [pt for pt in points if pt.pred_balance < Decimal("0.00")]
    if overdraft_days:
        deficit_periods.append({
            "period": f"{overdraft_days[0].target_date.isoformat()}",
            "reason": f"Projected balance dips below zero on {len(overdraft_days)} day(s)",
            "shortfall": abs(min(pt.pred_balance for pt in overdraft_days)),
        })

    total_pred_inc = sum((p.pred_income for p in points), start=Decimal("0.00"))
    total_pred_exp = sum((p.pred_expense for p in points), start=Decimal("0.00"))
    total_pred_rec_exp = sum((p.recurring_expense for p in points), start=Decimal("0.00"))
    total_pred_var_exp = sum((p.variable_expense for p in points), start=Decimal("0.00"))
    end_balance = points[-1].pred_balance if points else run.starting_balance
    min_balance = min((p.pred_balance for p in points), default=run.starting_balance)

    global_benchmark = None
    if FORECAST_BENCHMARK_PATH.exists():
        global_benchmark = json.loads(FORECAST_BENCHMARK_PATH.read_text(encoding="utf-8"))

    return {
        "run_id": run.id,
        "selected_model": run.selected_model,
        "horizon_days": run.horizon_days,
        "starting_balance": run.starting_balance,
        "projected_end_balance": end_balance,
        "min_projected_balance": min_balance,
        "total_projected_income": total_pred_inc,
        "total_projected_expense": total_pred_exp,
        "total_projected_recurring_expense": total_pred_rec_exp,
        "total_projected_variable_expense": total_pred_var_exp,
        "projected_net_cashflow": total_pred_inc - total_pred_exp,
        "currency": user.preferred_currency,
        "backtest_info": run.backtest_metrics_json or {},
        "global_benchmark": global_benchmark,
        "deficit_periods": deficit_periods,
        "monthly_breakdown": monthly_summary,
        "historical_tail": historical_tail,
        "points": [
            {
                "date": p.target_date.isoformat(),
                "pred_income": p.pred_income,
                "pred_expense": p.pred_expense,
                "pred_net": p.pred_net,
                "pred_balance": p.pred_balance,
                "balance_lower_80": p.balance_lower_80,
                "balance_upper_80": p.balance_upper_80,
                "recurring_expense": p.recurring_expense,
                "variable_expense": p.variable_expense,
            }
            for p in points
        ],
    }
