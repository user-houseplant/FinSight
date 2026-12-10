from datetime import date, datetime
from decimal import Decimal
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field


AccountType = Literal["checking", "savings", "credit_card", "wallet"]


class AccountCreateRequest(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    account_type: AccountType = "savings"
    institution: str | None = Field(default=None, max_length=120)
    currency: Literal["INR", "USD", "EUR", "GBP"] = "INR"
    current_balance: Decimal = Field(default=Decimal("0.00"), decimal_places=2)
    balance_as_of_date: date | None = None


class AccountUpdateRequest(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=120)
    account_type: AccountType | None = None
    institution: str | None = Field(default=None, max_length=120)
    current_balance: Decimal | None = Field(default=None, decimal_places=2)
    balance_as_of_date: date | None = None


class AccountResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    name: str
    account_type: str
    institution: str | None
    currency: str
    current_balance: Decimal
    balance_as_of_date: date | None
    is_demo: bool
    created_at: datetime


class AccountListResponse(BaseModel):
    accounts: list[AccountResponse]
    total_balance: Decimal
    currency: str
    data_mode: str
