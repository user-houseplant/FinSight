from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict


class ColumnMappingSchema(BaseModel):
    date_col: str
    description_col: str
    amount_col: str | None = None
    debit_col: str | None = None
    credit_col: str | None = None
    type_col: str | None = None
    balance_col: str | None = None


class UploadPreviewResponse(BaseModel):
    filename: str
    bank_format: str
    total_rows: int
    columns: list[str]
    inferred_mapping: ColumnMappingSchema
    sample_rows: list[dict[str, str]]


class UploadCommitResponse(BaseModel):
    batch_id: UUID
    filename: str
    bank_format: str
    total_rows: int
    inserted_rows: int
    duplicate_rows: int
    skipped_warnings: list[str]
    status: str


class UploadBatchResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    account_id: UUID
    filename: str
    bank_format: str | None
    total_rows: int
    inserted_rows: int
    duplicate_rows: int
    status: str
    is_demo: bool
    created_at: datetime
