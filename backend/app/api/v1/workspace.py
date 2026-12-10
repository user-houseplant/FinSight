from fastapi import APIRouter, Depends, Query
from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from app.api.deps import get_current_user
from app.core.database import get_db
from app.models.intelligence import (
    FinancialGoal,
    ForecastRun,
    Insight,
    SimulationScenario,
)
from app.models.ledger import RecurringGroup, Transaction, UserMerchantRule
from app.models.user import Account, UploadBatch, User
from app.schemas.auth import UserResponse
from app.schemas.workspace import (
    PurgeDataRequest,
    PurgeDataResponse,
    WorkspaceModeRequest,
    WorkspaceStatusResponse,
)
from app.services.demo_seeder import seed_demo_workspace

router = APIRouter(prefix="/workspace", tags=["workspace"])


def _count_rows(db: Session, model: type, user_id, is_demo: bool) -> int:
    return db.scalar(
        select(func.count()).select_from(model).where(
            model.user_id == user_id,
            model.is_demo == is_demo,
        )
    ) or 0


@router.get("/status", response_model=WorkspaceStatusResponse)
def get_workspace_status(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> WorkspaceStatusResponse:
    return WorkspaceStatusResponse(
        active_data_mode=current_user.active_data_mode,
        real_account_count=_count_rows(db, Account, current_user.id, False),
        demo_account_count=_count_rows(db, Account, current_user.id, True),
        real_transaction_count=_count_rows(db, Transaction, current_user.id, False),
        demo_transaction_count=_count_rows(db, Transaction, current_user.id, True),
    )


@router.post("/mode", response_model=UserResponse)
def set_workspace_mode(
    payload: WorkspaceModeRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> UserResponse:
    current_user.active_data_mode = payload.mode
    db.commit()
    db.refresh(current_user)
    return UserResponse.model_validate(current_user)


@router.post("/seed-demo")
def seed_demo_data(
    reset: bool = Query(default=False),
    switch_to_demo: bool = Query(default=True),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    """Seed a 12-month synthetic INR personal finance dataset into the user's Demo workspace."""
    result = seed_demo_workspace(db, current_user, reset=reset)
    if switch_to_demo and current_user.active_data_mode != "demo":
        current_user.active_data_mode = "demo"
        db.commit()
    return {
        "status": "ok",
        "active_data_mode": current_user.active_data_mode,
        **result,
    }


@router.delete("/purge-real-data", response_model=PurgeDataResponse)
def purge_real_data(
    _payload: PurgeDataRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> PurgeDataResponse:
    """Permanently delete all non-demo financial records belonging to the user."""
    uid = current_user.id

    db.execute(delete(Insight).where(Insight.user_id == uid, Insight.is_demo.is_(False)))
    db.execute(delete(SimulationScenario).where(SimulationScenario.user_id == uid, SimulationScenario.is_demo.is_(False)))
    db.execute(delete(FinancialGoal).where(FinancialGoal.user_id == uid, FinancialGoal.is_demo.is_(False)))
    db.execute(delete(ForecastRun).where(ForecastRun.user_id == uid, ForecastRun.is_demo.is_(False)))

    tx_res = db.execute(delete(Transaction).where(Transaction.user_id == uid, Transaction.is_demo.is_(False)))
    db.execute(delete(RecurringGroup).where(RecurringGroup.user_id == uid, RecurringGroup.is_demo.is_(False)))
    batch_res = db.execute(delete(UploadBatch).where(UploadBatch.user_id == uid, UploadBatch.is_demo.is_(False)))
    acc_res = db.execute(delete(Account).where(Account.user_id == uid, Account.is_demo.is_(False)))
    db.execute(delete(UserMerchantRule).where(UserMerchantRule.user_id == uid))

    db.commit()

    return PurgeDataResponse(
        deleted_transactions=tx_res.rowcount or 0,
        deleted_batches=batch_res.rowcount or 0,
        deleted_accounts=acc_res.rowcount or 0,
        message="All live user financial data has been permanently deleted.",
    )
