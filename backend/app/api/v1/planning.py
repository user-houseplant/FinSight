from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import get_current_user
from app.core.database import get_db
from app.models.intelligence import FinancialGoal, SimulationScenario
from app.models.user import User
from app.schemas.planning import (
    GoalCreateRequest,
    GoalResponse,
    GoalUpdateRequest,
    SavedScenarioResponse,
    SimulationRunRequest,
    SimulationRunResponse,
)
from app.services.planning_engine import (
    enrich_goal,
    get_workspace_baseline,
    run_what_if_simulation,
)

router = APIRouter(tags=["planning"])


@router.get("/goals", response_model=list[GoalResponse])
def list_goals(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[GoalResponse]:
    is_demo = current_user.active_data_mode == "demo"
    baseline = get_workspace_baseline(db, current_user)
    monthly_sav = baseline["monthly_savings"]

    goals = list(
        db.scalars(
            select(FinancialGoal)
            .where(FinancialGoal.user_id == current_user.id, FinancialGoal.is_demo == is_demo)
            .order_by(FinancialGoal.priority.asc(), FinancialGoal.created_at.asc())
        ).all()
    )
    return [enrich_goal(g, monthly_sav) for g in goals]


@router.post("/goals", response_model=GoalResponse, status_code=status.HTTP_201_CREATED)
def create_goal(
    payload: GoalCreateRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> GoalResponse:
    is_demo = current_user.active_data_mode == "demo"
    goal = FinancialGoal(
        user_id=current_user.id,
        name=payload.name.strip(),
        target_amount=payload.target_amount,
        current_amount=payload.current_amount,
        target_date=payload.target_date,
        monthly_contribution=payload.monthly_contribution,
        priority=payload.priority,
        status="completed" if payload.current_amount >= payload.target_amount else "active",
        is_demo=is_demo,
    )
    db.add(goal)
    db.commit()
    db.refresh(goal)
    baseline = get_workspace_baseline(db, current_user)
    return enrich_goal(goal, baseline["monthly_savings"])


@router.patch("/goals/{goal_id}", response_model=GoalResponse)
def update_goal(
    goal_id: UUID,
    payload: GoalUpdateRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> GoalResponse:
    is_demo = current_user.active_data_mode == "demo"
    goal = db.scalar(
        select(FinancialGoal).where(
            FinancialGoal.id == goal_id,
            FinancialGoal.user_id == current_user.id,
            FinancialGoal.is_demo == is_demo,
        )
    )
    if goal is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Financial goal not found")

    for k, v in payload.model_dump(exclude_unset=True).items():
        setattr(goal, k, v.strip() if isinstance(v, str) else v)

    if goal.current_amount >= goal.target_amount:
        goal.status = "completed"
    db.commit()
    db.refresh(goal)
    baseline = get_workspace_baseline(db, current_user)
    return enrich_goal(goal, baseline["monthly_savings"])


@router.delete("/goals/{goal_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_goal(
    goal_id: UUID,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> None:
    is_demo = current_user.active_data_mode == "demo"
    goal = db.scalar(
        select(FinancialGoal).where(
            FinancialGoal.id == goal_id,
            FinancialGoal.user_id == current_user.id,
            FinancialGoal.is_demo == is_demo,
        )
    )
    if goal is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Financial goal not found")
    db.delete(goal)
    db.commit()


@router.post("/simulations/run", response_model=SimulationRunResponse)
def run_simulation(
    payload: SimulationRunRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> SimulationRunResponse:
    return run_what_if_simulation(db, current_user, payload)


@router.get("/simulations", response_model=list[SavedScenarioResponse])
def list_saved_scenarios(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[SavedScenarioResponse]:
    is_demo = current_user.active_data_mode == "demo"
    rows = db.scalars(
        select(SimulationScenario)
        .where(SimulationScenario.user_id == current_user.id, SimulationScenario.is_demo == is_demo)
        .order_by(SimulationScenario.created_at.desc())
    ).all()
    return [SavedScenarioResponse.model_validate(r) for r in rows]


@router.post("/simulations", response_model=SavedScenarioResponse, status_code=status.HTTP_201_CREATED)
def save_simulation_scenario(
    payload: SimulationRunRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> SavedScenarioResponse:
    is_demo = current_user.active_data_mode == "demo"
    result = run_what_if_simulation(db, current_user, payload)
    scenario = SimulationScenario(
        user_id=current_user.id,
        name=payload.name.strip() or "Saved What-If",
        parameters_json=payload.model_dump(mode="json"),
        results_summary_json={
            "affordability_verdict": result.affordability_verdict,
            "affordability_reason": result.affordability_reason,
            "simulated_monthly_savings": str(result.simulated_monthly_savings),
            "end_balance_simulated": str(result.end_balance_simulated),
            "total_horizon_simulated_savings": str(result.total_horizon_simulated_savings),
        },
        is_demo=is_demo,
    )
    db.add(scenario)
    db.commit()
    db.refresh(scenario)
    return SavedScenarioResponse.model_validate(scenario)


@router.delete("/simulations/{scenario_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_simulation_scenario(
    scenario_id: UUID,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> None:
    is_demo = current_user.active_data_mode == "demo"
    row = db.scalar(
        select(SimulationScenario).where(
            SimulationScenario.id == scenario_id,
            SimulationScenario.user_id == current_user.id,
            SimulationScenario.is_demo == is_demo,
        )
    )
    if row is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Scenario not found")
    db.delete(row)
    db.commit()
