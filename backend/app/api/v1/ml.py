from fastapi import APIRouter, Depends
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.api.deps import get_current_user
from app.core.database import get_db
from app.models.ledger import Transaction, UserMerchantRule
from app.models.user import User
from app.services.ml_categorizer import load_benchmark_report

router = APIRouter(prefix="/ml", tags=["ml"])


@router.get("/categorization-report")
def get_categorization_report(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    """Return unseen-merchant ML benchmark metrics and user feedback loop statistics."""
    report = load_benchmark_report()
    is_demo = current_user.active_data_mode == "demo"

    total_tx = db.scalar(
        select(func.count())
        .select_from(Transaction)
        .where(Transaction.user_id == current_user.id, Transaction.is_demo == is_demo)
    ) or 0
    overridden_tx = db.scalar(
        select(func.count())
        .select_from(Transaction)
        .where(
            Transaction.user_id == current_user.id,
            Transaction.is_demo == is_demo,
            Transaction.is_category_overridden.is_(True),
        )
    ) or 0
    needs_review = db.scalar(
        select(func.count())
        .select_from(Transaction)
        .where(
            Transaction.user_id == current_user.id,
            Transaction.is_demo == is_demo,
            Transaction.is_category_overridden.is_(False),
            Transaction.prediction_confidence.is_not(None),
            Transaction.prediction_confidence < 0.65,
        )
    ) or 0
    learned_rules = db.scalar(
        select(func.count())
        .select_from(UserMerchantRule)
        .where(UserMerchantRule.user_id == current_user.id)
    ) or 0

    return {
        "benchmark": report,
        "workspace_feedback": {
            "total_transactions": total_tx,
            "user_overridden_count": overridden_tx,
            "needs_review_count": needs_review,
            "learned_merchant_rules": learned_rules,
        },
    }
