from datetime import date, datetime
from decimal import Decimal
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field


class RecurringGroupResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    merchant_id: UUID | None
    title: str
    direction: str
    cadence: str
    expected_amount: Decimal
    monthly_equivalent: Decimal
    amount_variance: Decimal
    next_expected_date: date | None
    last_seen_date: date | None
    confidence: float
    status: str
    last_amount_change_pct: float | None
    category_name: str | None = None
    category_color: str | None = None
    occurrence_count: int = 0
    is_demo: bool
    created_at: datetime


class RecurringSummaryStats(BaseModel):
    monthly_recurring_expense: Decimal
    annual_recurring_expense: Decimal
    monthly_recurring_income: Decimal
    recurring_share_of_spend_pct: float | None
    active_count: int
    price_alert_count: int


class RecurringListResponse(BaseModel):
    summary: RecurringSummaryStats
    items: list[RecurringGroupResponse]


class RecurringUpdateRequest(BaseModel):
    status: Literal["detected", "confirmed", "dismissed", "paused"] | None = None
    title: str | None = Field(default=None, min_length=1, max_length=160)
    expected_amount: Decimal | None = Field(default=None, gt=Decimal("0.00"))
    cadence: Literal["weekly", "biweekly", "monthly", "quarterly", "annual"] | None = None


class UpcomingPaymentItem(BaseModel):
    recurring_group_id: UUID
    title: str
    direction: str
    cadence: str
    expected_date: date
    expected_amount: Decimal
    status: str
    category_name: str | None = None
