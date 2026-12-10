from datetime import date
from decimal import Decimal
from uuid import UUID

from pydantic import BaseModel


class AnalyticsSummaryResponse(BaseModel):
    window_start: date | None
    window_end: date | None
    currency: str
    total_income: Decimal
    total_expense: Decimal
    gross_expense: Decimal
    total_refunds: Decimal
    net_savings: Decimal
    savings_rate_pct: float | None
    monthly_avg_income: Decimal
    monthly_avg_expense: Decimal
    transaction_count: int
    excluded_transfer_count: int

    # Month-over-Month comparison (latest month vs prior month)
    current_month_label: str | None
    previous_month_label: str | None
    current_month_income: Decimal
    previous_month_income: Decimal
    current_month_expense: Decimal
    previous_month_expense: Decimal
    income_mom_pct: float | None
    expense_mom_pct: float | None
    trailing_3m_avg_expense: Decimal | None

    # Largest drivers
    top_category_name: str | None
    top_category_amount: Decimal
    top_merchant_name: str | None
    top_merchant_amount: Decimal

    # Calculation-backed narrative highlights
    highlights: list[str]


class MonthlyCashflowPoint(BaseModel):
    month_key: str  # YYYY-MM
    label: str
    income: Decimal
    expense: Decimal
    net_savings: Decimal
    savings_rate_pct: float | None
    essential_expense: Decimal
    discretionary_expense: Decimal
    fixed_expense: Decimal
    variable_expense: Decimal


class CategoryBreakdownItem(BaseModel):
    category_id: UUID | None
    name: str
    slug: str
    color_hex: str
    essential_type: str
    total_amount: Decimal
    share_pct: float
    transaction_count: int
    current_month_amount: Decimal
    previous_month_amount: Decimal
    mom_change_pct: float | None


class MerchantSpendItem(BaseModel):
    merchant_id: UUID | None
    canonical_name: str
    category_name: str
    total_amount: Decimal
    share_pct: float
    cumulative_share_pct: float
    transaction_count: int
    avg_ticket: Decimal


class WeekdaySpendItem(BaseModel):
    weekday_index: int
    weekday_label: str
    total_amount: Decimal
    transaction_count: int
    avg_ticket: Decimal


class AnalyticsSplitsResponse(BaseModel):
    essential_amount: Decimal
    discretionary_amount: Decimal
    essential_pct: float
    discretionary_pct: float
    fixed_amount: Decimal
    variable_amount: Decimal
    fixed_pct: float
    variable_pct: float
    weekday_pattern: list[WeekdaySpendItem]
