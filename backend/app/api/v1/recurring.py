from datetime import date, timedelta
from decimal import Decimal
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import func, select, update
from sqlalchemy.orm import Session, joinedload

from app.api.deps import get_current_user
from app.core.database import get_db
from app.models.ledger import RecurringGroup, Transaction
from app.models.user import User
from app.schemas.recurring import (
    RecurringGroupResponse,
    RecurringListResponse,
    RecurringSummaryStats,
    RecurringUpdateRequest,
    UpcomingPaymentItem,
)
from app.services.analytics_engine import compute_summary, load_window_transactions, resolve_date_window
from app.services.recurring_detector import (
    advance_date_by_cadence,
    monthly_equivalent,
    sync_recurring_groups,
)

router = APIRouter(prefix="/recurring", tags=["recurring"])


def _build_recurring_list(db: Session, user: User) -> RecurringListResponse:
    is_demo = user.active_data_mode == "demo"
    groups = list(
        db.scalars(
            select(RecurringGroup)
            .where(RecurringGroup.user_id == user.id, RecurringGroup.is_demo == is_demo)
            .order_by(RecurringGroup.direction.asc(), RecurringGroup.expected_amount.desc())
        ).all()
    )

    # Fetch occurrence counts and representative category per group
    tx_rows = db.scalars(
        select(Transaction)
        .options(joinedload(Transaction.category))
        .where(
            Transaction.user_id == user.id,
            Transaction.is_demo == is_demo,
            Transaction.recurring_group_id.is_not(None),
        )
    ).all()
    counts_by_gid: dict[UUID, int] = {}
    cat_by_gid: dict[UUID, tuple[str, str]] = {}
    for tx in tx_rows:
        if tx.recurring_group_id:
            counts_by_gid[tx.recurring_group_id] = counts_by_gid.get(tx.recurring_group_id, 0) + 1
            if tx.category and tx.recurring_group_id not in cat_by_gid:
                cat_by_gid[tx.recurring_group_id] = (tx.category.name, tx.category.color_hex)

    items: list[RecurringGroupResponse] = []
    monthly_exp = Decimal("0.00")
    monthly_inc = Decimal("0.00")
    active_count = 0
    price_alerts = 0

    for g in groups:
        m_eq = monthly_equivalent(g.expected_amount, g.cadence)
        cat_info = cat_by_gid.get(g.id)
        items.append(
            RecurringGroupResponse(
                id=g.id,
                merchant_id=g.merchant_id,
                title=g.title,
                direction=g.direction,
                cadence=g.cadence,
                expected_amount=g.expected_amount,
                monthly_equivalent=m_eq,
                amount_variance=g.amount_variance,
                next_expected_date=g.next_expected_date,
                last_seen_date=g.last_seen_date,
                confidence=g.confidence,
                status=g.status,
                last_amount_change_pct=g.last_amount_change_pct,
                category_name=cat_info[0] if cat_info else None,
                category_color=cat_info[1] if cat_info else None,
                occurrence_count=counts_by_gid.get(g.id, 0),
                is_demo=g.is_demo,
                created_at=g.created_at,
            )
        )
        if g.status in {"detected", "confirmed"}:
            active_count += 1
            if g.direction == "debit":
                monthly_exp += m_eq
            else:
                monthly_inc += m_eq
            if g.last_amount_change_pct is not None and abs(g.last_amount_change_pct) >= 5.0:
                price_alerts += 1

    # Compare against average monthly spend over trailing 3 months
    win_start, win_end = resolve_date_window(db, user, None, 3, None, None)
    win_txs = load_window_transactions(db, user, None, win_start, win_end)
    summary = compute_summary(win_txs, win_start, win_end, user.preferred_currency)
    share_pct: float | None = None
    if summary.monthly_avg_expense > Decimal("0.00"):
        share_pct = round(float((monthly_exp / summary.monthly_avg_expense) * Decimal("100")), 1)

    return RecurringListResponse(
        summary=RecurringSummaryStats(
            monthly_recurring_expense=monthly_exp.quantize(Decimal("0.01")),
            annual_recurring_expense=(monthly_exp * Decimal("12")).quantize(Decimal("0.01")),
            monthly_recurring_income=monthly_inc.quantize(Decimal("0.01")),
            recurring_share_of_spend_pct=share_pct,
            active_count=active_count,
            price_alert_count=price_alerts,
        ),
        items=items,
    )


@router.get("", response_model=RecurringListResponse)
def list_recurring(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> RecurringListResponse:
    return _build_recurring_list(db, current_user)


@router.post("/detect")
def detect_recurring(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    stats = sync_recurring_groups(db, current_user)
    payload = _build_recurring_list(db, current_user)
    return {
        "detection": stats,
        "summary": payload.summary,
        "items": payload.items,
    }


@router.patch("/{group_id}", response_model=RecurringGroupResponse)
def update_recurring_group(
    group_id: UUID,
    payload: RecurringUpdateRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> RecurringGroupResponse:
    is_demo = current_user.active_data_mode == "demo"
    group = db.scalar(
        select(RecurringGroup).where(
            RecurringGroup.id == group_id,
            RecurringGroup.user_id == current_user.id,
            RecurringGroup.is_demo == is_demo,
        )
    )
    if group is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Recurring group not found")

    update_data = payload.model_dump(exclude_unset=True)
    for k, v in update_data.items():
        if isinstance(v, str):
            v = v.strip()
        setattr(group, k, v)

    if payload.status == "dismissed":
        db.execute(
            update(Transaction)
            .where(
                Transaction.user_id == current_user.id,
                Transaction.recurring_group_id == group.id,
            )
            .values(recurring_group_id=None)
        )

    db.commit()
    db.refresh(group)

    occ_count = db.scalar(
        select(func.count())
        .select_from(Transaction)
        .where(Transaction.recurring_group_id == group.id)
    ) or 0

    return RecurringGroupResponse(
        id=group.id,
        merchant_id=group.merchant_id,
        title=group.title,
        direction=group.direction,
        cadence=group.cadence,
        expected_amount=group.expected_amount,
        monthly_equivalent=monthly_equivalent(group.expected_amount, group.cadence),
        amount_variance=group.amount_variance,
        next_expected_date=group.next_expected_date,
        last_seen_date=group.last_seen_date,
        confidence=group.confidence,
        status=group.status,
        last_amount_change_pct=group.last_amount_change_pct,
        occurrence_count=occ_count,
        is_demo=group.is_demo,
        created_at=group.created_at,
    )


@router.get("/upcoming", response_model=list[UpcomingPaymentItem])
def get_upcoming_payments(
    days: int = Query(default=30, ge=7, le=180),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[UpcomingPaymentItem]:
    is_demo = current_user.active_data_mode == "demo"
    groups = list(
        db.scalars(
            select(RecurringGroup).where(
                RecurringGroup.user_id == current_user.id,
                RecurringGroup.is_demo == is_demo,
                RecurringGroup.status.in_(["detected", "confirmed"]),
                RecurringGroup.next_expected_date.is_not(None),
            )
        ).all()
    )
    if not groups:
        return []

    max_last_seen = max((g.last_seen_date for g in groups if g.last_seen_date), default=date.today())
    window_start = max_last_seen
    window_end = window_start + timedelta(days=days)

    # Map category name if available
    tx_cats = db.scalars(
        select(Transaction)
        .options(joinedload(Transaction.category))
        .where(
            Transaction.user_id == current_user.id,
            Transaction.is_demo == is_demo,
            Transaction.recurring_group_id.is_not(None),
        )
    ).all()
    cat_by_gid = {
        t.recurring_group_id: t.category.name
        for t in tx_cats
        if t.recurring_group_id and t.category
    }

    upcoming: list[UpcomingPaymentItem] = []
    for g in groups:
        dt = g.next_expected_date
        if dt is None:
            continue
        pref_day = g.last_seen_date.day if g.last_seen_date else dt.day
        while dt < window_start:
            dt = advance_date_by_cadence(dt, g.cadence, preferred_day=pref_day)
        while dt <= window_end:
            upcoming.append(
                UpcomingPaymentItem(
                    recurring_group_id=g.id,
                    title=g.title,
                    direction=g.direction,
                    cadence=g.cadence,
                    expected_date=dt,
                    expected_amount=g.expected_amount,
                    status=g.status,
                    category_name=cat_by_gid.get(g.id),
                )
            )
            dt = advance_date_by_cadence(dt, g.cadence, preferred_day=pref_day)

    upcoming.sort(key=lambda item: (item.expected_date, item.direction != "debit"))
    return upcoming
