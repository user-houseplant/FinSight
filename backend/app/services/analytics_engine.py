from collections import defaultdict
from datetime import date
from decimal import Decimal
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.orm import Session, joinedload

from app.models.ledger import Category, Transaction
from app.models.user import User
from app.schemas.analytics import (
    AnalyticsSplitsResponse,
    AnalyticsSummaryResponse,
    CategoryBreakdownItem,
    MerchantSpendItem,
    MonthlyCashflowPoint,
    WeekdaySpendItem,
)

FIXED_CATEGORY_SLUGS = {"rent-housing", "emi-loans", "utilities", "subscriptions", "investments"}
WEEKDAY_NAMES = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]
MONTH_ABBR = ["", "Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]


def _month_key(d: date) -> str:
    return f"{d.year:04d}-{d.month:02d}"


def _month_label(month_key: str) -> str:
    year_s, month_s = month_key.split("-")
    return f"{MONTH_ABBR[int(month_s)]} '{year_s[2:]}"


def _shift_month_start(anchor: date, months_back: int) -> date:
    year = anchor.year
    month = anchor.month - months_back
    while month <= 0:
        month += 12
        year -= 1
    return date(year, month, 1)


def _pct_change(current: Decimal, previous: Decimal) -> float | None:
    if previous <= Decimal("0.00"):
        return None
    return round(float(((current - previous) / previous) * Decimal("100")), 1)


def resolve_date_window(
    db: Session,
    user: User,
    account_id: UUID | None,
    months: int | None,
    start_date: date | None,
    end_date: date | None,
) -> tuple[date | None, date | None]:
    if start_date or end_date:
        return start_date, end_date

    is_demo = user.active_data_mode == "demo"
    stmt = select(func.min(Transaction.txn_date), func.max(Transaction.txn_date)).where(
        Transaction.user_id == user.id,
        Transaction.is_demo == is_demo,
    )
    if account_id:
        stmt = stmt.where(Transaction.account_id == account_id)

    min_dt, max_dt = db.execute(stmt).one()
    if max_dt is None:
        return None, None
    if months is None:
        return min_dt, max_dt

    win_start = _shift_month_start(max_dt, max(0, months - 1))
    if min_dt and win_start < min_dt:
        win_start = min_dt
    return win_start, max_dt


def load_window_transactions(
    db: Session,
    user: User,
    account_id: UUID | None,
    win_start: date | None,
    win_end: date | None,
) -> list[Transaction]:
    is_demo = user.active_data_mode == "demo"
    stmt = (
        select(Transaction)
        .options(joinedload(Transaction.category), joinedload(Transaction.merchant))
        .where(Transaction.user_id == user.id, Transaction.is_demo == is_demo)
        .order_by(Transaction.txn_date.asc())
    )
    if account_id:
        stmt = stmt.where(Transaction.account_id == account_id)
    if win_start:
        stmt = stmt.where(Transaction.txn_date >= win_start)
    if win_end:
        stmt = stmt.where(Transaction.txn_date <= win_end)
    return list(db.scalars(stmt).all())


def _is_fixed_tx(tx: Transaction) -> bool:
    if tx.recurring_group_id is not None:
        return True
    slug = tx.category.slug if tx.category else ""
    return slug in FIXED_CATEGORY_SLUGS


def _is_essential_tx(tx: Transaction) -> bool:
    if tx.category is None:
        return False
    return tx.category.essential_type == "essential"


def compute_monthly_series(txs: list[Transaction]) -> list[MonthlyCashflowPoint]:
    buckets: dict[str, dict[str, Decimal]] = defaultdict(
        lambda: {
            "income": Decimal("0.00"),
            "gross_expense": Decimal("0.00"),
            "refunds": Decimal("0.00"),
            "essential": Decimal("0.00"),
            "discretionary": Decimal("0.00"),
            "fixed": Decimal("0.00"),
            "variable": Decimal("0.00"),
        }
    )

    for tx in txs:
        if tx.txn_type == "internal_transfer":
            continue
        mk = _month_key(tx.txn_date)
        b = buckets[mk]
        if tx.txn_type == "income":
            b["income"] += tx.amount
        elif tx.txn_type == "refund":
            b["refunds"] += tx.amount
        elif tx.txn_type == "expense":
            b["gross_expense"] += tx.amount
            if _is_essential_tx(tx):
                b["essential"] += tx.amount
            else:
                b["discretionary"] += tx.amount
            if _is_fixed_tx(tx):
                b["fixed"] += tx.amount
            else:
                b["variable"] += tx.amount

    series: list[MonthlyCashflowPoint] = []
    for mk in sorted(buckets.keys()):
        b = buckets[mk]
        net_exp = max(Decimal("0.00"), b["gross_expense"] - b["refunds"])
        net_sav = b["income"] - net_exp
        sr = round(float((net_sav / b["income"]) * Decimal("100")), 1) if b["income"] > Decimal("0.00") else None
        series.append(
            MonthlyCashflowPoint(
                month_key=mk,
                label=_month_label(mk),
                income=b["income"],
                expense=net_exp,
                net_savings=net_sav,
                savings_rate_pct=sr,
                essential_expense=b["essential"],
                discretionary_expense=b["discretionary"],
                fixed_expense=b["fixed"],
                variable_expense=b["variable"],
            )
        )
    return series


def compute_category_breakdown(txs: list[Transaction]) -> list[CategoryBreakdownItem]:
    month_keys = sorted({_month_key(t.txn_date) for t in txs if t.txn_type != "internal_transfer"})
    curr_mk = month_keys[-1] if month_keys else None
    prev_mk = month_keys[-2] if len(month_keys) >= 2 else None

    agg: dict[str, dict] = {}
    total_net_expense = Decimal("0.00")

    for tx in txs:
        if tx.txn_type not in {"expense", "refund"}:
            continue
        cat: Category | None = tx.category
        slug = cat.slug if cat else "other"
        if slug not in agg:
            agg[slug] = {
                "category_id": cat.id if cat else None,
                "name": cat.name if cat else "Other",
                "slug": slug,
                "color_hex": cat.color_hex if cat else "#94a3b8",
                "essential_type": cat.essential_type if cat else "discretionary",
                "gross": Decimal("0.00"),
                "refund": Decimal("0.00"),
                "count": 0,
                "curr_gross": Decimal("0.00"),
                "curr_refund": Decimal("0.00"),
                "prev_gross": Decimal("0.00"),
                "prev_refund": Decimal("0.00"),
            }
        entry = agg[slug]
        mk = _month_key(tx.txn_date)
        if tx.txn_type == "expense":
            entry["gross"] += tx.amount
            entry["count"] += 1
            if mk == curr_mk:
                entry["curr_gross"] += tx.amount
            elif mk == prev_mk:
                entry["prev_gross"] += tx.amount
        else:
            entry["refund"] += tx.amount
            if mk == curr_mk:
                entry["curr_refund"] += tx.amount
            elif mk == prev_mk:
                entry["prev_refund"] += tx.amount

    items: list[CategoryBreakdownItem] = []
    for entry in agg.values():
        net_amt = max(Decimal("0.00"), entry["gross"] - entry["refund"])
        if net_amt <= Decimal("0.00"):
            continue
        total_net_expense += net_amt
        curr_amt = max(Decimal("0.00"), entry["curr_gross"] - entry["curr_refund"])
        prev_amt = max(Decimal("0.00"), entry["prev_gross"] - entry["prev_refund"])
        items.append(
            CategoryBreakdownItem(
                category_id=entry["category_id"],
                name=entry["name"],
                slug=entry["slug"],
                color_hex=entry["color_hex"],
                essential_type=entry["essential_type"],
                total_amount=net_amt,
                share_pct=0.0,
                transaction_count=entry["count"],
                current_month_amount=curr_amt,
                previous_month_amount=prev_amt,
                mom_change_pct=_pct_change(curr_amt, prev_amt),
            )
        )

    items.sort(key=lambda x: x.total_amount, reverse=True)
    if total_net_expense > Decimal("0.00"):
        for item in items:
            item.share_pct = round(float((item.total_amount / total_net_expense) * Decimal("100")), 1)
    return items


def compute_merchant_breakdown(txs: list[Transaction], limit: int = 12) -> list[MerchantSpendItem]:
    agg: dict[str, dict] = {}
    total_expense = Decimal("0.00")

    for tx in txs:
        if tx.txn_type != "expense":
            continue
        m_key = str(tx.merchant_id) if tx.merchant_id else tx.clean_description.lower()
        if m_key not in agg:
            agg[m_key] = {
                "merchant_id": tx.merchant_id,
                "canonical_name": tx.merchant.canonical_name if tx.merchant else tx.clean_description,
                "category_name": tx.category.name if tx.category else "Other",
                "total": Decimal("0.00"),
                "count": 0,
            }
        agg[m_key]["total"] += tx.amount
        agg[m_key]["count"] += 1
        total_expense += tx.amount

    sorted_merchants = sorted(agg.values(), key=lambda x: x["total"], reverse=True)[:limit]
    results: list[MerchantSpendItem] = []
    cumulative = Decimal("0.00")

    for m in sorted_merchants:
        share = round(float((m["total"] / total_expense) * Decimal("100")), 1) if total_expense > 0 else 0.0
        cumulative += m["total"]
        cum_share = round(float((cumulative / total_expense) * Decimal("100")), 1) if total_expense > 0 else 0.0
        avg_ticket = (m["total"] / Decimal(m["count"])).quantize(Decimal("0.01"))
        results.append(
            MerchantSpendItem(
                merchant_id=m["merchant_id"],
                canonical_name=m["canonical_name"],
                category_name=m["category_name"],
                total_amount=m["total"],
                share_pct=share,
                cumulative_share_pct=cum_share,
                transaction_count=m["count"],
                avg_ticket=avg_ticket,
            )
        )
    return results


def compute_splits(txs: list[Transaction]) -> AnalyticsSplitsResponse:
    essential = Decimal("0.00")
    discretionary = Decimal("0.00")
    fixed = Decimal("0.00")
    variable = Decimal("0.00")

    weekday_totals: dict[int, Decimal] = {i: Decimal("0.00") for i in range(7)}
    weekday_counts: dict[int, int] = {i: 0 for i in range(7)}

    for tx in txs:
        if tx.txn_type != "expense":
            continue
        if _is_essential_tx(tx):
            essential += tx.amount
        else:
            discretionary += tx.amount

        if _is_fixed_tx(tx):
            fixed += tx.amount
        else:
            variable += tx.amount

        wd = tx.txn_date.weekday()
        weekday_totals[wd] += tx.amount
        weekday_counts[wd] += 1

    ed_total = essential + discretionary
    fv_total = fixed + variable

    essential_pct = round(float((essential / ed_total) * Decimal("100")), 1) if ed_total > 0 else 0.0
    discretionary_pct = round(100.0 - essential_pct, 1) if ed_total > 0 else 0.0

    fixed_pct = round(float((fixed / fv_total) * Decimal("100")), 1) if fv_total > 0 else 0.0
    variable_pct = round(100.0 - fixed_pct, 1) if fv_total > 0 else 0.0

    weekday_pattern = []
    for wd in range(7):
        cnt = weekday_counts[wd]
        tot = weekday_totals[wd]
        avg = (tot / Decimal(cnt)).quantize(Decimal("0.01")) if cnt > 0 else Decimal("0.00")
        weekday_pattern.append(
            WeekdaySpendItem(
                weekday_index=wd,
                weekday_label=WEEKDAY_NAMES[wd],
                total_amount=tot,
                transaction_count=cnt,
                avg_ticket=avg,
            )
        )

    return AnalyticsSplitsResponse(
        essential_amount=essential,
        discretionary_amount=discretionary,
        essential_pct=essential_pct,
        discretionary_pct=discretionary_pct,
        fixed_amount=fixed,
        variable_amount=variable,
        fixed_pct=fixed_pct,
        variable_pct=variable_pct,
        weekday_pattern=weekday_pattern,
    )


def compute_summary(
    txs: list[Transaction],
    win_start: date | None,
    win_end: date | None,
    currency: str,
) -> AnalyticsSummaryResponse:
    total_income = Decimal("0.00")
    gross_expense = Decimal("0.00")
    total_refunds = Decimal("0.00")
    excluded_transfers = 0
    active_count = 0

    for tx in txs:
        if tx.txn_type == "internal_transfer":
            excluded_transfers += 1
            continue
        active_count += 1
        if tx.txn_type == "income":
            total_income += tx.amount
        elif tx.txn_type == "refund":
            total_refunds += tx.amount
        elif tx.txn_type == "expense":
            gross_expense += tx.amount

    total_expense = max(Decimal("0.00"), gross_expense - total_refunds)
    net_savings = total_income - total_expense
    savings_rate_pct = (
        round(float((net_savings / total_income) * Decimal("100")), 1)
        if total_income > Decimal("0.00")
        else None
    )

    series = compute_monthly_series(txs)
    num_months = max(1, len(series))
    monthly_avg_income = (total_income / Decimal(num_months)).quantize(Decimal("0.01"))
    monthly_avg_expense = (total_expense / Decimal(num_months)).quantize(Decimal("0.01"))

    curr_pt = series[-1] if series else None
    prev_pt = series[-2] if len(series) >= 2 else None

    curr_inc = curr_pt.income if curr_pt else Decimal("0.00")
    prev_inc = prev_pt.income if prev_pt else Decimal("0.00")
    curr_exp = curr_pt.expense if curr_pt else Decimal("0.00")
    prev_exp = prev_pt.expense if prev_pt else Decimal("0.00")

    trailing_pts = series[-4:-1] if len(series) >= 4 else series[:-1]
    trailing_3m_avg = (
        (sum((p.expense for p in trailing_pts), Decimal("0.00")) / Decimal(len(trailing_pts))).quantize(Decimal("0.01"))
        if trailing_pts
        else None
    )

    cats = compute_category_breakdown(txs)
    merchants = compute_merchant_breakdown(txs, limit=1)
    splits = compute_splits(txs)

    top_cat = cats[0] if cats else None
    top_merch = merchants[0] if merchants else None

    # Build concise calculation-backed highlights
    highlights: list[str] = []
    symbol = "₹" if currency == "INR" else f"{currency} "

    if savings_rate_pct is not None:
        highlights.append(
            f"Net savings rate is {savings_rate_pct:.1f}% across the selected window ({symbol}{net_savings:,.0f} saved on {symbol}{total_income:,.0f} income)."
        )

    if splits.fixed_pct > 0:
        highlights.append(
            f"Fixed commitments account for {splits.fixed_pct:.1f}% of expenses ({symbol}{splits.fixed_amount:,.0f}), while variable spend is {splits.variable_pct:.1f}%."
        )

    # Find largest MoM category jump (>10%)
    rising_cats = [
        c for c in cats if c.mom_change_pct is not None and c.mom_change_pct >= 10.0 and c.current_month_amount >= Decimal("500.00")
    ]
    if rising_cats and curr_pt and prev_pt:
        biggest_jump = max(rising_cats, key=lambda c: c.mom_change_pct or 0.0)
        highlights.append(
            f"{biggest_jump.name} rose {biggest_jump.mom_change_pct:.1f}% in {curr_pt.label} vs. {prev_pt.label} ({symbol}{biggest_jump.current_month_amount:,.0f} vs. {symbol}{biggest_jump.previous_month_amount:,.0f})."
        )
    elif top_cat:
        highlights.append(
            f"Largest spending category is {top_cat.name} at {top_cat.share_pct:.1f}% of total spend ({symbol}{top_cat.total_amount:,.0f})."
        )

    if excluded_transfers > 0:
        highlights.append(
            f"{excluded_transfers} internal/credit-card transfer(s) were automatically excluded to avoid double-counting."
        )

    return AnalyticsSummaryResponse(
        window_start=win_start,
        window_end=win_end,
        currency=currency,
        total_income=total_income,
        total_expense=total_expense,
        gross_expense=gross_expense,
        total_refunds=total_refunds,
        net_savings=net_savings,
        savings_rate_pct=savings_rate_pct,
        monthly_avg_income=monthly_avg_income,
        monthly_avg_expense=monthly_avg_expense,
        transaction_count=active_count,
        excluded_transfer_count=excluded_transfers,
        current_month_label=curr_pt.label if curr_pt else None,
        previous_month_label=prev_pt.label if prev_pt else None,
        current_month_income=curr_inc,
        previous_month_income=prev_inc,
        current_month_expense=curr_exp,
        previous_month_expense=prev_exp,
        income_mom_pct=_pct_change(curr_inc, prev_inc),
        expense_mom_pct=_pct_change(curr_exp, prev_exp),
        trailing_3m_avg_expense=trailing_3m_avg,
        top_category_name=top_cat.name if top_cat else None,
        top_category_amount=top_cat.total_amount if top_cat else Decimal("0.00"),
        top_merchant_name=top_merch.canonical_name if top_merch else None,
        top_merchant_amount=top_merch.total_amount if top_merch else Decimal("0.00"),
        highlights=highlights,
    )
