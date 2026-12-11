from collections import defaultdict
from dataclasses import dataclass
from datetime import date, timedelta
from decimal import Decimal
from statistics import median
from uuid import UUID

import numpy as np
from sqlalchemy import select
from sqlalchemy.orm import Session, joinedload

from app.models.ledger import RecurringGroup, Transaction
from app.models.user import User

CADENCE_MONTHLY_FACTOR: dict[str, Decimal] = {
    "weekly": Decimal("4.3333"),
    "biweekly": Decimal("2.1667"),
    "monthly": Decimal("1.0000"),
    "quarterly": Decimal("0.3333"),
    "annual": Decimal("0.0833"),
}

BOOSTED_CATEGORY_SLUGS = {"subscriptions", "emi-loans", "rent-housing", "utilities", "investments", "salary-income"}


@dataclass
class DetectedCandidate:
    key: str
    merchant_id: UUID | None
    title: str
    direction: str
    cadence: str
    expected_amount: Decimal
    amount_variance: Decimal
    next_expected_date: date
    last_seen_date: date
    confidence: float
    last_amount_change_pct: float | None
    transaction_ids: list[UUID]


def _add_months(d: date, months: int, preferred_day: int | None = None) -> date:
    total_months = (d.year * 12 + (d.month - 1)) + months
    year = total_months // 12
    month = (total_months % 12) + 1
    if month == 12:
        max_day = 31
    else:
        max_day = (date(year, month + 1, 1) - timedelta(days=1)).day
    day = min(preferred_day or d.day, max_day)
    return date(year, month, day)


def advance_date_by_cadence(d: date, cadence: str, preferred_day: int | None = None) -> date:
    if cadence == "weekly":
        return d + timedelta(days=7)
    if cadence == "biweekly":
        return d + timedelta(days=14)
    if cadence == "monthly":
        return _add_months(d, 1, preferred_day)
    if cadence == "quarterly":
        return _add_months(d, 3, preferred_day)
    if cadence == "annual":
        return _add_months(d, 12, preferred_day)
    return _add_months(d, 1, preferred_day)


def monthly_equivalent(amount: Decimal, cadence: str) -> Decimal:
    factor = CADENCE_MONTHLY_FACTOR.get(cadence, Decimal("1.0000"))
    return (amount * factor).quantize(Decimal("0.01"))


def _cluster_by_amount(txs: list[Transaction]) -> list[list[Transaction]]:
    """
    Split a merchant's transactions into amount-consistent sub-clusters so
    e.g. a ₹1,499 subscription isn't mixed with ₹12,000 retail purchases.
    Adjacent clusters with non-overlapping date ranges and <= 60% step change
    are merged so subscription price hikes stay in one commitment.
    """
    if not txs:
        return []
    ordered = sorted(txs, key=lambda t: t.amount)
    clusters: list[list[Transaction]] = [[ordered[0]]]
    for tx in ordered[1:]:
        curr_cluster = clusters[-1]
        med = median([float(t.amount) for t in curr_cluster])
        tol = max(100.0, med * 0.35)
        if abs(float(tx.amount) - med) <= tol:
            curr_cluster.append(tx)
        else:
            clusters.append([tx])

    # Merge sequential step-changes (e.g. Netflix ₹499 -> ₹649) when date spans don't overlap
    if len(clusters) > 1:
        merged: list[list[Transaction]] = [clusters[0]]
        for nxt in clusters[1:]:
            prev = merged[-1]
            prev_dates = [t.txn_date for t in prev]
            nxt_dates = [t.txn_date for t in nxt]
            prev_med = median([float(t.amount) for t in prev])
            nxt_med = median([float(t.amount) for t in nxt])
            disjoint = max(prev_dates) < min(nxt_dates) or max(nxt_dates) < min(prev_dates)
            within_step = abs(nxt_med - prev_med) / max(1.0, prev_med) <= 0.65
            if disjoint and within_step:
                merged[-1] = prev + nxt
            else:
                merged.append(nxt)
        clusters = merged

    return [sorted(c, key=lambda t: t.txn_date) for c in clusters]


def _classify_cadence(
    txs: list[Transaction],
    anchor_date: date | None = None,
) -> DetectedCandidate | None:
    if len(txs) < 2:
        return None

    # Deduplicate multiple charges on exact same day (sum or keep first representative date)
    daily_txs: list[Transaction] = []
    seen_dates: set[date] = set()
    for tx in txs:
        if tx.txn_date not in seen_dates:
            seen_dates.add(tx.txn_date)
            daily_txs.append(tx)

    if len(daily_txs) < 2:
        return None

    dates = [t.txn_date for t in daily_txs]
    intervals = [(dates[i] - dates[i - 1]).days for i in range(1, len(dates))]
    # Filter out tiny jitter intervals (< 3 days) when computing primary cadence
    valid_intervals = [d for d in intervals if d >= 3]
    if not valid_intervals:
        return None

    med_interval = float(np.median(valid_intervals))
    q75, q25 = np.percentile(valid_intervals, [75, 25])
    iqr = float(q75 - q25)

    amounts = [float(t.amount) for t in daily_txs]
    med_amount = float(np.median(amounts))
    std_amount = float(np.std(amounts))
    cv_amount = std_amount / max(1.0, med_amount)

    cadence: str | None = None
    if 5.5 <= med_interval <= 8.5 and iqr <= 2.5 and len(daily_txs) >= 3 and cv_amount <= 0.18:
        cadence = "weekly"
    elif 12.5 <= med_interval <= 16.5 and iqr <= 3.0 and len(daily_txs) >= 3 and cv_amount <= 0.18:
        cadence = "biweekly"
    elif 25.0 <= med_interval <= 35.0 and iqr <= 6.0:
        if len(daily_txs) == 2:
            # Stricter bar for 2-cycle detection to avoid coincidental habits
            if 27 <= valid_intervals[0] <= 33 and cv_amount <= 0.12:
                cadence = "monthly"
        else:
            cadence = "monthly"
    elif 82.0 <= med_interval <= 98.0 and iqr <= 10.0 and cv_amount <= 0.20:
        cadence = "quarterly"
    elif 350.0 <= med_interval <= 380.0 and iqr <= 14.0 and cv_amount <= 0.20:
        cadence = "annual"

    if cadence is None:
        return None

    # Compute confidence score
    cycle_score = min(1.0, len(daily_txs) / 5.0) * 0.35
    regularity_score = max(0.0, 1.0 - (iqr / max(1.0, med_interval))) * 0.35
    stability_score = max(0.0, 1.0 - min(1.0, cv_amount * 2.5)) * 0.20

    cat_slug = daily_txs[-1].category.slug if daily_txs[-1].category else ""
    cat_boost = 0.10 if cat_slug in BOOSTED_CATEGORY_SLUGS else 0.03
    confidence = round(min(0.99, cycle_score + regularity_score + stability_score + cat_boost), 3)

    if confidence < 0.45:
        return None

    # Price change detection: latest vs median of prior occurrences
    latest_amt = Decimal(daily_txs[-1].amount)
    prior_amts = [float(t.amount) for t in daily_txs[:-1]]
    prior_med = Decimal(str(round(float(np.median(prior_amts)), 2)))
    price_change_pct: float | None = None
    if prior_med > Decimal("0.00"):
        pct = float(((latest_amt - prior_med) / prior_med) * Decimal("100"))
        if abs(pct) >= 5.0:
            price_change_pct = round(pct, 1)

    preferred_day = int(round(float(np.median([d.day for d in dates]))))
    last_seen = dates[-1]
    ref_today = anchor_date or date.today()
    next_dt = advance_date_by_cadence(last_seen, cadence, preferred_day=preferred_day)
    while next_dt < ref_today:
        next_dt = advance_date_by_cadence(next_dt, cadence, preferred_day=preferred_day)

    first_tx = daily_txs[-1]
    title = first_tx.merchant.canonical_name if first_tx.merchant else first_tx.clean_description
    group_key = f"{first_tx.merchant_id or title.lower()}|{first_tx.direction}|{cadence}|{round(med_amount, -1)}"

    return DetectedCandidate(
        key=group_key,
        merchant_id=first_tx.merchant_id,
        title=title[:160],
        direction=first_tx.direction,
        cadence=cadence,
        expected_amount=latest_amt.quantize(Decimal("0.01")),
        amount_variance=Decimal(str(round(std_amount, 2))).quantize(Decimal("0.01")),
        next_expected_date=next_dt,
        last_seen_date=last_seen,
        confidence=confidence,
        last_amount_change_pct=price_change_pct,
        transaction_ids=[t.id for t in txs],
    )


def detect_candidates_from_transactions(
    txs: list[Transaction],
    anchor_date: date | None = None,
) -> list[DetectedCandidate]:
    """Pure detection algorithm over a list of Transaction objects (reusable for benchmarks)."""
    grouped: dict[tuple[str, str], list[Transaction]] = defaultdict(list)
    for tx in txs:
        if tx.txn_type not in {"expense", "income"}:
            continue
        m_key = str(tx.merchant_id) if tx.merchant_id else tx.clean_description.lower().strip()
        grouped[(m_key, tx.direction)].append(tx)

    candidates: list[DetectedCandidate] = []
    for (_m_key, _direction), group_txs in grouped.items():
        for sub_cluster in _cluster_by_amount(group_txs):
            cand = _classify_cadence(sub_cluster, anchor_date=anchor_date)
            if cand is not None:
                candidates.append(cand)

    candidates.sort(key=lambda c: (c.direction != "debit", -float(c.expected_amount)))
    return candidates


def sync_recurring_groups(db: Session, user: User) -> dict[str, int]:
    """Detect recurring payments for the active workspace and persist RecurringGroup records."""
    is_demo = user.active_data_mode == "demo"
    txs = list(
        db.scalars(
            select(Transaction)
            .options(joinedload(Transaction.merchant), joinedload(Transaction.category))
            .where(
                Transaction.user_id == user.id,
                Transaction.is_demo == is_demo,
                Transaction.txn_type.in_(["expense", "income"]),
            )
            .order_by(Transaction.txn_date.asc())
        ).all()
    )

    anchor_date = max((t.txn_date for t in txs), default=date.today())
    candidates = detect_candidates_from_transactions(txs, anchor_date=anchor_date)

    existing_groups = list(
        db.scalars(
            select(RecurringGroup).where(
                RecurringGroup.user_id == user.id,
                RecurringGroup.is_demo == is_demo,
            )
        ).all()
    )
    existing_by_sig: dict[tuple[str, str, str], RecurringGroup] = {
        (str(g.merchant_id or g.title.lower()), g.direction, g.cadence): g
        for g in existing_groups
    }

    tx_by_id = {t.id: t for t in txs}
    created_count = 0
    updated_count = 0

    for cand in candidates:
        sig = (str(cand.merchant_id or cand.title.lower()), cand.direction, cand.cadence)
        group = existing_by_sig.get(sig)
        if group is None:
            group = RecurringGroup(
                user_id=user.id,
                merchant_id=cand.merchant_id,
                title=cand.title,
                direction=cand.direction,
                cadence=cand.cadence,
                expected_amount=cand.expected_amount,
                amount_variance=cand.amount_variance,
                next_expected_date=cand.next_expected_date,
                last_seen_date=cand.last_seen_date,
                confidence=cand.confidence,
                status="detected",
                last_amount_change_pct=cand.last_amount_change_pct,
                is_demo=is_demo,
            )
            db.add(group)
            db.flush()
            existing_by_sig[sig] = group
            created_count += 1
        else:
            # Preserve user-curated title & status if confirmed/dismissed/paused
            if group.status == "detected":
                group.title = cand.title
            group.expected_amount = cand.expected_amount
            group.amount_variance = cand.amount_variance
            group.next_expected_date = cand.next_expected_date
            group.last_seen_date = cand.last_seen_date
            group.confidence = cand.confidence
            group.last_amount_change_pct = cand.last_amount_change_pct
            updated_count += 1

        if group.status != "dismissed":
            for tid in cand.transaction_ids:
                if tid in tx_by_id:
                    tx_by_id[tid].recurring_group_id = group.id

    db.commit()
    return {
        "detected_total": len(candidates),
        "created": created_count,
        "updated": updated_count,
    }
