from datetime import date, datetime
from decimal import Decimal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field


class GoalCreateRequest(BaseModel):
    name: str = Field(min_length=1, max_length=160)
    target_amount: Decimal = Field(gt=Decimal("0.00"))
    current_amount: Decimal = Field(default=Decimal("0.00"), ge=Decimal("0.00"))
    target_date: date | None = None
    monthly_contribution: Decimal = Field(default=Decimal("0.00"), ge=Decimal("0.00"))
    priority: int = Field(default=1, ge=1, le=5)


class GoalUpdateRequest(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=160)
    target_amount: Decimal | None = Field(default=None, gt=Decimal("0.00"))
    current_amount: Decimal | None = Field(default=None, ge=Decimal("0.00"))
    target_date: date | None = None
    monthly_contribution: Decimal | None = Field(default=None, ge=Decimal("0.00"))
    priority: int | None = Field(default=None, ge=1, le=5)
    status: str | None = None


class GoalResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    name: str
    target_amount: Decimal
    current_amount: Decimal
    remaining_amount: Decimal
    progress_pct: float
    target_date: date | None
    monthly_contribution: Decimal
    required_monthly_savings: Decimal | None
    estimated_months_to_goal: float | None
    projected_completion_date: date | None
    feasibility_status: str
    priority: int
    status: str
    is_demo: bool
    created_at: datetime


class SimulationRunRequest(BaseModel):
    name: str = Field(default="Custom Scenario", max_length=160)
    horizon_months: int = Field(default=6, ge=1, le=24)
    discretionary_cut_pct: float = Field(default=0.0, ge=0.0, le=90.0)
    expense_shock_pct: float = Field(default=0.0, ge=-50.0, le=100.0)
    income_change_monthly: Decimal = Field(default=Decimal("0.00"))
    one_time_purchase_amount: Decimal = Field(default=Decimal("0.00"), ge=Decimal("0.00"))
    one_time_purchase_month: int = Field(default=1, ge=1, le=24)
    safety_buffer_amount: Decimal = Field(default=Decimal("25000.00"), ge=Decimal("0.00"))
    cancelled_recurring_ids: list[UUID] = Field(default_factory=list)


class SimulationPoint(BaseModel):
    month_index: int
    month_label: str
    baseline_balance: Decimal
    simulated_balance: Decimal
    baseline_savings: Decimal
    simulated_savings: Decimal


class GoalImpactItem(BaseModel):
    goal_id: UUID
    name: str
    baseline_months: float | None
    simulated_months: float | None
    months_delta: float | None


class SimulationRunResponse(BaseModel):
    currency: str
    horizon_months: int
    starting_balance: Decimal
    baseline_monthly_income: Decimal
    baseline_monthly_expense: Decimal
    baseline_monthly_discretionary: Decimal
    baseline_monthly_savings: Decimal
    simulated_monthly_savings: Decimal
    monthly_savings_delta: Decimal
    total_horizon_baseline_savings: Decimal
    total_horizon_simulated_savings: Decimal
    end_balance_baseline: Decimal
    end_balance_simulated: Decimal
    min_simulated_balance: Decimal
    affordability_verdict: str
    affordability_reason: str
    series: list[SimulationPoint]
    goal_impacts: list[GoalImpactItem]


class SavedScenarioResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    name: str
    parameters_json: dict
    results_summary_json: dict
    created_at: datetime
