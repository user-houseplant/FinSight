from datetime import date, timedelta
from decimal import Decimal
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.intelligence import FinancialGoal
from app.models.ledger import RecurringGroup
from app.models.user import Account, User
from app.schemas.planning import (
    GoalImpactItem,
    GoalResponse,
    SimulationPoint,
    SimulationRunRequest,
    SimulationRunResponse,
)
from app.services.analytics_engine import (
    compute_splits,
    compute_summary,
    load_window_transactions,
    resolve_date_window,
)
from app.services.recurring_detector import monthly_equivalent

MONTH_ABBR = ["", "Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]


def _add_months_approx(start: date, months: float) -> date:
    days = int(round(months * 30.4375))
    return start + timedelta(days=max(0, days))


def _months_between(start: date, end: date) -> float:
    return max(0.25, (end - start).days / 30.4375)


def get_workspace_baseline(db: Session, user: User) -> dict[str, Decimal]:
    """Compute baseline monthly income, expenses, discretionary spend, savings, and starting balance."""
    is_demo = user.active_data_mode == "demo"
    accounts = list(
        db.scalars(
            select(Account).where(Account.user_id == user.id, Account.is_demo == is_demo)
        ).all()
    )
    starting_balance = sum((a.current_balance for a in accounts), start=Decimal("0.00"))

    win_start, win_end = resolve_date_window(db, user, None, 3, None, None)
    txs = load_window_transactions(db, user, None, win_start, win_end)
    if not txs:
        return {
            "starting_balance": starting_balance,
            "monthly_income": Decimal("0.00"),
            "monthly_expense": Decimal("0.00"),
            "monthly_discretionary": Decimal("0.00"),
            "monthly_savings": Decimal("0.00"),
        }

    summary = compute_summary(txs, win_start, win_end, user.preferred_currency)
    splits = compute_splits(txs)
    num_months = Decimal(max(1, len({(t.txn_date.year, t.txn_date.month) for t in txs if t.txn_type != "internal_transfer"})))
    monthly_disc = (splits.discretionary_amount / num_months).quantize(Decimal("0.01"))
    monthly_inc = summary.monthly_avg_income
    monthly_exp = summary.monthly_avg_expense
    return {
        "starting_balance": starting_balance,
        "monthly_income": monthly_inc,
        "monthly_expense": monthly_exp,
        "monthly_discretionary": min(monthly_exp, monthly_disc),
        "monthly_savings": (monthly_inc - monthly_exp).quantize(Decimal("0.01")),
    }


def enrich_goal(goal: FinancialGoal, monthly_savings_capacity: Decimal) -> GoalResponse:
    remaining = max(Decimal("0.00"), goal.target_amount - goal.current_amount)
    progress = (
        round(min(100.0, float((goal.current_amount / goal.target_amount) * Decimal("100"))), 1)
        if goal.target_amount > Decimal("0.00")
        else 0.0
    )

    today = date.today()
    required_monthly: Decimal | None = None
    if goal.target_date and remaining > Decimal("0.00"):
        months_avail = Decimal(str(round(_months_between(today, goal.target_date), 2)))
        required_monthly = (remaining / max(Decimal("0.5"), months_avail)).quantize(Decimal("0.01"))

    effective_monthly = goal.monthly_contribution if goal.monthly_contribution > Decimal("0.00") else monthly_savings_capacity
    est_months: float | None = None
    proj_date: date | None = None

    if remaining <= Decimal("0.00"):
        feasibility = "completed"
        est_months = 0.0
        proj_date = today
    elif effective_monthly > Decimal("0.00"):
        est_months = round(float(remaining / effective_monthly), 1)
        proj_date = _add_months_approx(today, est_months)
        if required_monthly is not None:
            if effective_monthly >= required_monthly:
                feasibility = "on_track"
            elif effective_monthly >= required_monthly * Decimal("0.75"):
                feasibility = "tight"
            else:
                feasibility = "shortfall"
        else:
            feasibility = "on_track" if monthly_savings_capacity >= effective_monthly else "tight"
    else:
        feasibility = "shortfall"

    return GoalResponse(
        id=goal.id,
        name=goal.name,
        target_amount=goal.target_amount,
        current_amount=goal.current_amount,
        remaining_amount=remaining,
        progress_pct=progress,
        target_date=goal.target_date,
        monthly_contribution=goal.monthly_contribution,
        required_monthly_savings=required_monthly,
        estimated_months_to_goal=est_months,
        projected_completion_date=proj_date,
        feasibility_status=feasibility,
        priority=goal.priority,
        status=goal.status,
        is_demo=goal.is_demo,
        created_at=goal.created_at,
    )


def run_what_if_simulation(
    db: Session,
    user: User,
    req: SimulationRunRequest,
) -> SimulationRunResponse:
    is_demo = user.active_data_mode == "demo"
    baseline = get_workspace_baseline(db, user)

    base_bal = baseline["starting_balance"]
    base_inc = baseline["monthly_income"]
    base_exp = baseline["monthly_expense"]
    base_disc = baseline["monthly_discretionary"]
    base_sav = baseline["monthly_savings"]

    # Calculate savings from cancelled recurring commitments
    cancelled_monthly = Decimal("0.00")
    if req.cancelled_recurring_ids:
        rec_items = db.scalars(
            select(RecurringGroup).where(
                RecurringGroup.user_id == user.id,
                RecurringGroup.is_demo == is_demo,
                RecurringGroup.id.in_(req.cancelled_recurring_ids),
                RecurringGroup.direction == "debit",
            )
        ).all()
        cancelled_monthly = sum(
            (monthly_equivalent(r.expected_amount, r.cadence) for r in rec_items),
            start=Decimal("0.00"),
        )

    disc_cut_amt = (base_disc * Decimal(str(req.discretionary_cut_pct / 100.0))).quantize(Decimal("0.01"))
    exp_after_cuts = max(Decimal("0.00"), base_exp - disc_cut_amt - cancelled_monthly)
    shock_multiplier = Decimal("1.0") + Decimal(str(req.expense_shock_pct / 100.0))
    sim_monthly_exp = max(Decimal("0.00"), (exp_after_cuts * shock_multiplier).quantize(Decimal("0.01")))
    sim_monthly_inc = max(Decimal("0.00"), (base_inc + req.income_change_monthly).quantize(Decimal("0.01")))
    sim_monthly_sav = (sim_monthly_inc - sim_monthly_exp).quantize(Decimal("0.01"))

    today = date.today()
    cur_year, cur_month = today.year, today.month
    run_base_bal = base_bal
    run_sim_bal = base_bal
    min_sim_bal = base_bal
    series: list[SimulationPoint] = []
    tot_base_sav = Decimal("0.00")
    tot_sim_sav = Decimal("0.00")

    for m_idx in range(1, req.horizon_months + 1):
        cur_month += 1
        if cur_month > 12:
            cur_month = 1
            cur_year += 1
        label = f"{MONTH_ABBR[cur_month]} '{str(cur_year)[2:]}"

        month_purchase = (
            req.one_time_purchase_amount
            if req.one_time_purchase_amount > Decimal("0.00") and m_idx == req.one_time_purchase_month
            else Decimal("0.00")
        )
        m_sim_sav = (sim_monthly_sav - month_purchase).quantize(Decimal("0.01"))

        run_base_bal = (run_base_bal + base_sav).quantize(Decimal("0.01"))
        run_sim_bal = (run_sim_bal + m_sim_sav).quantize(Decimal("0.01"))
        if run_sim_bal < min_sim_bal:
            min_sim_bal = run_sim_bal

        tot_base_sav += base_sav
        tot_sim_sav += m_sim_sav

        series.append(
            SimulationPoint(
                month_index=m_idx,
                month_label=label,
                baseline_balance=run_base_bal,
                simulated_balance=run_sim_bal,
                baseline_savings=base_sav,
                simulated_savings=m_sim_sav,
            )
        )

    # Affordability verdict
    symbol = "₹" if user.preferred_currency == "INR" else f"{user.preferred_currency} "
    if min_sim_bal < Decimal("0.00"):
        verdict = "unaffordable"
        reason = f"Scenario drives projected balance negative ({symbol}{min_sim_bal:,.0f}) at its lowest point."
    elif min_sim_bal < req.safety_buffer_amount:
        verdict = "tight"
        reason = f"Balance stays positive ({symbol}{min_sim_bal:,.0f}) but dips below your {symbol}{req.safety_buffer_amount:,.0f} safety buffer."
    elif sim_monthly_sav < Decimal("0.00"):
        verdict = "tight"
        reason = f"Monthly net cash flow is negative ({symbol}{sim_monthly_sav:,.0f}/mo), eroding savings over time."
    else:
        verdict = "affordable"
        reason = f"Remains above your {symbol}{req.safety_buffer_amount:,.0f} buffer (lowest balance {symbol}{min_sim_bal:,.0f}) with {symbol}{sim_monthly_sav:,.0f}/mo net savings."

    # Impact on active financial goals
    goals = list(
        db.scalars(
            select(FinancialGoal)
            .where(FinancialGoal.user_id == user.id, FinancialGoal.is_demo == is_demo)
            .order_by(FinancialGoal.priority.asc())
        ).all()
    )
    goal_impacts: list[GoalImpactItem] = []
    for g in goals:
        remaining = max(Decimal("0.00"), g.target_amount - g.current_amount)
        if remaining <= Decimal("0.00"):
            goal_impacts.append(GoalImpactItem(goal_id=g.id, name=g.name, baseline_months=0.0, simulated_months=0.0, months_delta=0.0))
            continue
        base_m = round(float(remaining / base_sav), 1) if base_sav > Decimal("0.00") else None
        sim_m = round(float(remaining / sim_monthly_sav), 1) if sim_monthly_sav > Decimal("0.00") else None
        delta_m = round(sim_m - base_m, 1) if (base_m is not None and sim_m is not None) else None
        goal_impacts.append(
            GoalImpactItem(
                goal_id=g.id,
                name=g.name,
                baseline_months=base_m,
                simulated_months=sim_m,
                months_delta=delta_m,
            )
        )

    return SimulationRunResponse(
        currency=user.preferred_currency,
        horizon_months=req.horizon_months,
        starting_balance=base_bal,
        baseline_monthly_income=base_inc,
        baseline_monthly_expense=base_exp,
        baseline_monthly_discretionary=base_disc,
        baseline_monthly_savings=base_sav,
        simulated_monthly_savings=sim_monthly_sav,
        monthly_savings_delta=(sim_monthly_sav - base_sav).quantize(Decimal("0.01")),
        total_horizon_baseline_savings=tot_base_sav,
        total_horizon_simulated_savings=tot_sim_sav,
        end_balance_baseline=run_base_bal,
        end_balance_simulated=run_sim_bal,
        min_simulated_balance=min_sim_bal,
        affordability_verdict=verdict,
        affordability_reason=reason,
        series=series,
        goal_impacts=goal_impacts,
    )
