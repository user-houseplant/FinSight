from typing import Literal

from pydantic import BaseModel, Field


class WorkspaceModeRequest(BaseModel):
    mode: Literal["real", "demo"]


class WorkspaceStatusResponse(BaseModel):
    active_data_mode: str
    real_account_count: int
    demo_account_count: int
    real_transaction_count: int
    demo_transaction_count: int


class PurgeDataRequest(BaseModel):
    confirm: Literal["DELETE_MY_DATA"] = Field(
        description="Explicit confirmation phrase required to purge real financial data."
    )


class PurgeDataResponse(BaseModel):
    deleted_transactions: int
    deleted_batches: int
    deleted_accounts: int
    message: str
