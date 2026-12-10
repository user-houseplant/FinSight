from datetime import date
from uuid import UUID

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.api.deps import get_current_user
from app.core.database import get_db
from app.models.user import User
from app.schemas.analytics import (
    AnalyticsSplitsResponse,
    AnalyticsSummaryResponse,
    CategoryBreakdownItem,
    MerchantSpendItem,
    MonthlyCashflowPoint,
)
from app.services.analytics_engine import (
    compute_category_breakdown,
    compute_merchant_breakdown,
    compute_monthly_series,
    compute_splits,
    compute_summary,
    load_window_transactions,
    resolve_date_window,
)

router = APIRouter(prefix="/analytics", tags=["analytics"])


@router.get("/summary", response_model=AnalyticsSummaryResponse)
def get_analytics_summary(
    months: int | None = Query(default=6, ge=1, le=60),
    account_id: UUID | None = Query(default=None),
    start_date: date | None = Query(default=None),
    end_date: date | None = Query(default=None),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> AnalyticsSummaryResponse:
    win_start, win_end = resolve_date_window(db, current_user, account_id, months, start_date, end_date)
    txs = load_window_transactions(db, current_user, account_id, win_start, win_end)
    return compute_summary(txs, win_start, win_end, current_user.preferred_currency)


@router.get("/cashflow-series", response_model=list[MonthlyCashflowPoint])
def get_cashflow_series(
    months: int | None = Query(default=12, ge=1, le=60),
    account_id: UUID | None = Query(default=None),
    start_date: date | None = Query(default=None),
    end_date: date | None = Query(default=None),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[MonthlyCashflowPoint]:
    win_start, win_end = resolve_date_window(db, current_user, account_id, months, start_date, end_date)
    txs = load_window_transactions(db, current_user, account_id, win_start, win_end)
    return compute_monthly_series(txs)


@router.get("/categories", response_model=list[CategoryBreakdownItem])
def get_category_breakdown(
    months: int | None = Query(default=6, ge=1, le=60),
    account_id: UUID | None = Query(default=None),
    start_date: date | None = Query(default=None),
    end_date: date | None = Query(default=None),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[CategoryBreakdownItem]:
    win_start, win_end = resolve_date_window(db, current_user, account_id, months, start_date, end_date)
    txs = load_window_transactions(db, current_user, account_id, win_start, win_end)
    return compute_category_breakdown(txs)


@router.get("/merchants", response_model=list[MerchantSpendItem])
def get_top_merchants(
    months: int | None = Query(default=6, ge=1, le=60),
    limit: int = Query(default=10, ge=1, le=50),
    account_id: UUID | None = Query(default=None),
    start_date: date | None = Query(default=None),
    end_date: date | None = Query(default=None),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[MerchantSpendItem]:
    win_start, win_end = resolve_date_window(db, current_user, account_id, months, start_date, end_date)
    txs = load_window_transactions(db, current_user, account_id, win_start, win_end)
    return compute_merchant_breakdown(txs, limit=limit)


@router.get("/splits", response_model=AnalyticsSplitsResponse)
def get_analytics_splits(
    months: int | None = Query(default=6, ge=1, le=60),
    account_id: UUID | None = Query(default=None),
    start_date: date | None = Query(default=None),
    end_date: date | None = Query(default=None),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> AnalyticsSplitsResponse:
    win_start, win_end = resolve_date_window(db, current_user, account_id, months, start_date, end_date)
    txs = load_window_transactions(db, current_user, account_id, win_start, win_end)
    return compute_splits(txs)
