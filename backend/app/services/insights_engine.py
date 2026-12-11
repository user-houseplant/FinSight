from datetime import date
from decimal import Decimal

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.models.intelligence import FinancialGoal, Insight
from app.models.ledger import RecurringGroup
from app.models.user import User
from app.services.analytics_engine import (
    compute_category_breakdown,
    compute_monthly_series,
    compute_summary,
    load_window_transactions,
    resolve_date_window,
)
from app.services.planning_engine import enrich_goal, get_workspace_baseline
from app.services.recurring_detector import monthly_equivalent, sync_recurring_groups


def _fmt_money(amt: Decimal, currency: str) -> str:
    sym = "₹" if currency == "INR" else f"{currency} "
    return f"{sym}{amt:,.0f}"


def generate_explainable_insights(db: Session, user: User) -> list[Insight]:
    """
    Compute audit-backed, deterministic financial insights from the user's ledger,
    recurring commitments, and savings goals (zero external LLM exposure).
    """
    is_demo = user.active_data_mode == "demo"
    currency = user.preferred_currency

    # Clear active non-dismissed insights before regenerating fresh calculations
    db.execute(
        delete(Insight).where(
            Insight.user_id == user.id,
            Insight.is_demo == is_demo,
            Insight.is_dismissed.is_(False),
        )
    )

    win_start, win_end = resolve_date_window(db, user, None, 6, None, None)
    txs = load_window_transactions(db, user, None, win_start, win_end)
    if not txs:
        db.commit()
        return []

    summary = compute_summary(txs, win_start, win_end, currency)
    series = compute_monthly_series(txs)
    cats = compute_category_breakdown(txs)

    generated: list[Insight] = []

    # 1. Category MoM Spike or Savings
    if summary.current_month_label and summary.previous_month_label:
        spikes = [
            c for c in cats
            if c.mom_change_pct is not None
            and c.mom_change_pct >= 12.0
            and c.current_month_amount >= Decimal("500.00")
        ]
        if spikes:
            top_spike = max(spikes, key=lambda c: c.mom_change_pct or 0.0)
            generated.append(
                Insight(
                    user_id=user.id,
                    insight_type="category_mom_spike",
                    severity="warning" if (top_spike.mom_change_pct or 0) >= 20 else "info",
                    title=f"{top_spike.name} rose {top_spike.mom_change_pct:.1f}% vs. {summary.previous_month_label}",
                    summary=(
                        f"Your {top_spike.name} spending in {summary.current_month_label} reached "
                        f"{_fmt_money(top_spike.current_month_amount, currency)} compared with "
                        f"{_fmt_money(top_spike.previous_month_amount, currency)} in {summary.previous_month_label}."
                    ),
                    evidence_json={
                        "metric": "category_mom_change",
                        "category": top_spike.name,
                        "current_period": summary.current_month_label,
                        "previous_period": summary.previous_month_label,
                        "current_amount": str(top_spike.current_month_amount),
                        "previous_amount": str(top_spike.previous_month_amount),
                        "delta_pct": top_spike.mom_change_pct,
                        "transaction_count": top_spike.transaction_count,
                    },
                    period_start=win_start,
                    period_end=win_end,
                    is_demo=is_demo,
                )
            )

    # 2. Discretionary Spend vs. 3-Month Average
    if len(series) >= 3:
        curr_disc = series[-1].discretionary_expense
        prior_3 = series[-4:-1] if len(series) >= 4 else series[:-1]
        avg_disc = (sum((p.discretionary_expense for p in prior_3), start=Decimal("0.00")) / Decimal(len(prior_3))).quantize(Decimal("0.01"))
        if avg_disc > Decimal("0.00"):
            disc_delta_pct = round(float(((curr_disc - avg_disc) / avg_disc) * Decimal("100")), 1)
            if abs(disc_delta_pct) >= 8.0:
                direction_word = "higher" if disc_delta_pct > 0 else "lower"
                generated.append(
                    Insight(
                        user_id=user.id,
                        insight_type="discretionary_vs_3m_avg",
                        severity="warning" if disc_delta_pct > 15 else ("positive" if disc_delta_pct < -10 else "info"),
                        title=f"Discretionary spending is {abs(disc_delta_pct):.1f}% {direction_word} than 3-month average",
                        summary=(
                            f"In {series[-1].label}, discretionary outflows were {_fmt_money(curr_disc, currency)} "
                            f"versus a trailing 3-month average of {_fmt_money(avg_disc, currency)}."
                        ),
                        evidence_json={
                            "metric": "discretionary_vs_trailing_3m",
                            "current_month": series[-1].label,
                            "current_discretionary": str(curr_disc),
                            "trailing_3m_avg": str(avg_disc),
                            "delta_pct": disc_delta_pct,
                            "months_compared": [p.label for p in prior_3],
                        },
                        period_start=win_start,
                        period_end=win_end,
                        is_demo=is_demo,
                    )
                )

    # 3. Recurring Commitments Share of Monthly Spending
    rec_groups = list(
        db.scalars(
            select(RecurringGroup).where(
                RecurringGroup.user_id == user.id,
                RecurringGroup.is_demo == is_demo,
                RecurringGroup.status.in_(["detected", "confirmed"]),
            )
        ).all()
    )
    if not rec_groups:
        sync_recurring_groups(db, user)
        rec_groups = list(
            db.scalars(
                select(RecurringGroup).where(
                    RecurringGroup.user_id == user.id,
                    RecurringGroup.is_demo == is_demo,
                    RecurringGroup.status.in_(["detected", "confirmed"]),
                )
            ).all()
        )

    debit_recs = [g for g in rec_groups if g.direction == "debit"]
    if debit_recs and summary.monthly_avg_expense > Decimal("0.00"):
        monthly_rec_total = sum(
            (monthly_equivalent(g.expected_amount, g.cadence) for g in debit_recs),
            start=Decimal("0.00"),
        ).quantize(Decimal("0.01"))
        rec_share = round(float((monthly_rec_total / summary.monthly_avg_expense) * Decimal("100")), 1)
        generated.append(
            Insight(
                user_id=user.id,
                insight_type="recurring_commitment_share",
                severity="warning" if rec_share >= 65.0 else "info",
                title=f"Recurring commitments account for {rec_share:.1f}% of monthly spending",
                summary=(
                    f"Across {len(debit_recs)} active commitment(s), fixed recurring obligations total "
                    f"{_fmt_money(monthly_rec_total, currency)}/mo out of {_fmt_money(summary.monthly_avg_expense, currency)} average monthly spend."
                ),
                evidence_json={
                    "metric": "recurring_share_of_spend",
                    "monthly_recurring_total": str(monthly_rec_total),
                    "monthly_avg_expense": str(summary.monthly_avg_expense),
                    "share_pct": rec_share,
                    "top_commitments": [
                        {"title": g.title, "cadence": g.cadence, "monthly_eq": str(monthly_equivalent(g.expected_amount, g.cadence))}
                        for g in sorted(debit_recs, key=lambda x: x.expected_amount, reverse=True)[:4]
                    ],
                },
                period_start=win_start,
                period_end=win_end,
                is_demo=is_demo,
            )
        )

    # 4. Recurring Price-Creep Alert
    hikes = [g for g in debit_recs if g.last_amount_change_pct is not None and g.last_amount_change_pct >= 5.0]
    if hikes:
        biggest_hike = max(hikes, key=lambda g: g.last_amount_change_pct or 0.0)
        generated.append(
            Insight(
                user_id=user.id,
                insight_type="recurring_price_hike",
                severity="warning",
                title=f"{biggest_hike.title} increased by {biggest_hike.last_amount_change_pct:.1f}%",
                summary=(
                    f"Your {biggest_hike.cadence} charge for {biggest_hike.title} rose to "
                    f"{_fmt_money(biggest_hike.expected_amount, currency)}, up {biggest_hike.last_amount_change_pct:.1f}% from its prior baseline."
                ),
                evidence_json={
                    "metric": "recurring_price_change",
                    "title": biggest_hike.title,
                    "cadence": biggest_hike.cadence,
                    "latest_amount": str(biggest_hike.expected_amount),
                    "change_pct": biggest_hike.last_amount_change_pct,
                },
                period_start=win_start,
                period_end=win_end,
                is_demo=is_demo,
            )
        )

    # 5. Savings Rate & Goal Velocity
    baseline = get_workspace_baseline(db, user)
    monthly_sav = baseline["monthly_savings"]
    goals = list(
        db.scalars(
            select(FinancialGoal)
            .where(FinancialGoal.user_id == user.id, FinancialGoal.is_demo == is_demo)
            .order_by(FinancialGoal.priority.asc())
        ).all()
    )
    if goals:
        primary_goal = goals[0]
        enriched = enrich_goal(primary_goal, monthly_sav)
        if enriched.estimated_months_to_goal is not None and enriched.remaining_amount > Decimal("0.00"):
            generated.append(
                Insight(
                    user_id=user.id,
                    insight_type="goal_velocity",
                    severity="positive" if enriched.feasibility_status == "on_track" else "warning",
                    title=f"'{primary_goal.name}' ETA: ~{enriched.estimated_months_to_goal:.1f} months",
                    summary=(
                        f"With {_fmt_money(enriched.remaining_amount, currency)} remaining and "
                        f"{_fmt_money(primary_goal.monthly_contribution or monthly_sav, currency)}/mo savings velocity, "
                        f"projected completion is {enriched.projected_completion_date.isoformat() if enriched.projected_completion_date else 'N/A'}."
                    ),
                    evidence_json={
                        "metric": "goal_completion_estimate",
                        "goal_name": primary_goal.name,
                        "remaining_amount": str(enriched.remaining_amount),
                        "monthly_velocity": str(primary_goal.monthly_contribution or monthly_sav),
                        "estimated_months": enriched.estimated_months_to_goal,
                        "feasibility": enriched.feasibility_status,
                    },
                    period_start=win_start,
                    period_end=win_end,
                    is_demo=is_demo,
                )
            )
    elif summary.savings_rate_pct is not None:
        generated.append(
            Insight(
                user_id=user.id,
                insight_type="savings_rate_health",
                severity="positive" if summary.savings_rate_pct >= 20.0 else ("warning" if summary.savings_rate_pct < 10.0 else "info"),
                title=f"Current savings rate is {summary.savings_rate_pct:.1f}%",
                summary=(
                    f"You retained {_fmt_money(summary.net_savings, currency)} out of "
                    f"{_fmt_money(summary.total_income, currency)} total income over the last 6 months."
                ),
                evidence_json={
                    "metric": "net_savings_rate",
                    "total_income": str(summary.total_income),
                    "total_expense": str(summary.total_expense),
                    "net_savings": str(summary.net_savings),
                    "savings_rate_pct": summary.savings_rate_pct,
                },
                period_start=win_start,
                period_end=win_end,
                is_demo=is_demo,
            )
        )

    for ins in generated:
        db.add(ins)
    db.commit()
    for ins in generated:
        db.refresh(ins)
    return generated
