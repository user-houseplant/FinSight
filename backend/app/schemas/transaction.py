from datetime import date, datetime
from decimal import Decimal
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict


class TransactionCategoryMini(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    name: str
    slug: str
    essential_type: str
    color_hex: str


class TransactionMerchantMini(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    canonical_name: str
    normalized_key: str


class TransactionResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    account_id: UUID
    batch_id: UUID | None
    txn_date: date
    raw_description: str
    clean_description: str
    amount: Decimal
    direction: str
    txn_type: str
    prediction_confidence: float | None
    is_category_overridden: bool
    is_demo: bool
    metadata_json: dict | None
    category: TransactionCategoryMini | None
    merchant: TransactionMerchantMini | None
    created_at: datetime


class TransactionListResponse(BaseModel):
    items: list[TransactionResponse]
    total: int
    page: int
    page_size: int
    needs_review_count: int


class TransactionUpdateRequest(BaseModel):
    category_id: UUID | None = None
    txn_type: Literal["income", "expense", "internal_transfer", "refund"] | None = None
    apply_to_merchant: bool = False


class TransactionUpdateResponse(BaseModel):
    transaction: TransactionResponse
    updated_similar_count: int
