import csv
import io
from datetime import date
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, status
from fastapi.responses import StreamingResponse
from sqlalchemy import Select, func, or_, select
from sqlalchemy.orm import Session, joinedload

from app.api.deps import get_current_user
from app.core.database import get_db
from app.models.ledger import Category, Merchant, Transaction, UserMerchantRule
from app.models.user import User
from app.schemas.transaction import (
    TransactionListResponse,
    TransactionResponse,
    TransactionUpdateRequest,
    TransactionUpdateResponse,
)
from app.services.categorizer import classify_transaction
from app.services.csv_parser import sanitize_csv_cell
from app.services.merchant_normalizer import normalize_merchant

router = APIRouter(prefix="/transactions", tags=["transactions"])


def _apply_filters(
    stmt: Select,
    user: User,
    q: str | None,
    account_id: UUID | None,
    category_id: UUID | None,
    txn_type: str | None,
    start_date: date | None,
    end_date: date | None,
    needs_review: bool,
) -> Select:
    is_demo = user.active_data_mode == "demo"
    stmt = stmt.where(Transaction.user_id == user.id, Transaction.is_demo == is_demo)

    if account_id:
        stmt = stmt.where(Transaction.account_id == account_id)
    if category_id:
        stmt = stmt.where(Transaction.category_id == category_id)
    if txn_type:
        stmt = stmt.where(Transaction.txn_type == txn_type)
    if start_date:
        stmt = stmt.where(Transaction.txn_date >= start_date)
    if end_date:
        stmt = stmt.where(Transaction.txn_date <= end_date)
    if needs_review:
        stmt = stmt.where(
            Transaction.is_category_overridden.is_(False),
            Transaction.prediction_confidence.is_not(None),
            Transaction.prediction_confidence < 0.65,
        )
    if q and q.strip():
        pattern = f"%{q.strip()}%"
        stmt = stmt.outerjoin(Merchant, Transaction.merchant_id == Merchant.id).where(
            or_(
                Transaction.raw_description.ilike(pattern),
                Transaction.clean_description.ilike(pattern),
                Merchant.canonical_name.ilike(pattern),
            )
        )
    return stmt


@router.get("", response_model=TransactionListResponse)
def list_transactions(
    q: str | None = Query(default=None),
    account_id: UUID | None = Query(default=None),
    category_id: UUID | None = Query(default=None),
    txn_type: str | None = Query(default=None),
    start_date: date | None = Query(default=None),
    end_date: date | None = Query(default=None),
    needs_review: bool = Query(default=False),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=50, ge=1, le=200),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> TransactionListResponse:
    base_stmt = _apply_filters(
        select(Transaction),
        current_user,
        q,
        account_id,
        category_id,
        txn_type,
        start_date,
        end_date,
        needs_review,
    )
    total = db.scalar(select(func.count()).select_from(base_stmt.subquery())) or 0

    is_demo = current_user.active_data_mode == "demo"
    needs_review_count = db.scalar(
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

    items = list(
        db.scalars(
            base_stmt.options(joinedload(Transaction.category), joinedload(Transaction.merchant))
            .order_by(Transaction.txn_date.desc(), Transaction.created_at.desc())
            .offset((page - 1) * page_size)
            .limit(page_size)
        ).all()
    )

    return TransactionListResponse(
        items=[TransactionResponse.model_validate(item) for item in items],
        total=total,
        page=page,
        page_size=page_size,
        needs_review_count=needs_review_count,
    )


@router.patch("/{transaction_id}", response_model=TransactionUpdateResponse)
def update_transaction(
    transaction_id: UUID,
    payload: TransactionUpdateRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> TransactionUpdateResponse:
    is_demo = current_user.active_data_mode == "demo"
    tx = db.scalar(
        select(Transaction)
        .options(joinedload(Transaction.category), joinedload(Transaction.merchant))
        .where(
            Transaction.id == transaction_id,
            Transaction.user_id == current_user.id,
            Transaction.is_demo == is_demo,
        )
    )
    if tx is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Transaction not found")

    if payload.category_id is not None:
        cat = db.get(Category, payload.category_id)
        if cat is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Category not found")
        tx.category_id = cat.id
        tx.is_category_overridden = True

    if payload.txn_type is not None:
        tx.txn_type = payload.txn_type

    updated_similar = 0
    if payload.apply_to_merchant and tx.merchant is not None and tx.category_id is not None:
        rule = db.scalar(
            select(UserMerchantRule).where(
                UserMerchantRule.user_id == current_user.id,
                UserMerchantRule.match_type == "exact_merchant",
                UserMerchantRule.match_value == tx.merchant.normalized_key,
            )
        )
        if rule is None:
            rule = UserMerchantRule(
                user_id=current_user.id,
                match_type="exact_merchant",
                match_value=tx.merchant.normalized_key,
                category_id=tx.category_id,
                txn_type_override=payload.txn_type,
            )
            db.add(rule)
        else:
            rule.category_id = tx.category_id
            if payload.txn_type is not None:
                rule.txn_type_override = payload.txn_type

        similar_txs = db.scalars(
            select(Transaction).where(
                Transaction.user_id == current_user.id,
                Transaction.is_demo == is_demo,
                Transaction.merchant_id == tx.merchant_id,
                Transaction.id != tx.id,
                Transaction.is_category_overridden.is_(False),
            )
        ).all()
        for other in similar_txs:
            other.category_id = tx.category_id
            other.is_category_overridden = True
            if payload.txn_type is not None:
                other.txn_type = payload.txn_type
            updated_similar += 1

    db.commit()
    db.refresh(tx)
    tx = db.scalar(
        select(Transaction)
        .options(joinedload(Transaction.category), joinedload(Transaction.merchant))
        .where(Transaction.id == tx.id)
    )
    return TransactionUpdateResponse(
        transaction=TransactionResponse.model_validate(tx),
        updated_similar_count=updated_similar,
    )


@router.get("/export")
def export_transactions_csv(
    q: str | None = Query(default=None),
    account_id: UUID | None = Query(default=None),
    category_id: UUID | None = Query(default=None),
    txn_type: str | None = Query(default=None),
    start_date: date | None = Query(default=None),
    end_date: date | None = Query(default=None),
    needs_review: bool = Query(default=False),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> StreamingResponse:
    stmt = _apply_filters(
        select(Transaction),
        current_user,
        q,
        account_id,
        category_id,
        txn_type,
        start_date,
        end_date,
        needs_review,
    )
    rows = db.scalars(
        stmt.options(joinedload(Transaction.category), joinedload(Transaction.merchant))
        .order_by(Transaction.txn_date.desc())
    ).all()

    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(["Date", "Merchant", "Clean Description", "Raw Description", "Direction", "Type", "Category", "Amount"])
    for tx in rows:
        writer.writerow([
            tx.txn_date.isoformat(),
            sanitize_csv_cell(tx.merchant.canonical_name if tx.merchant else ""),
            sanitize_csv_cell(tx.clean_description),
            sanitize_csv_cell(tx.raw_description),
            tx.direction,
            tx.txn_type,
            tx.category.name if tx.category else "Uncategorized",
            f"{tx.amount:.2f}",
        ])

    buf.seek(0)
    return StreamingResponse(
        iter([buf.getvalue()]),
        media_type="text/csv",
        headers={"Content-Disposition": 'attachment; filename="finsight_transactions.csv"'},
    )


@router.post("/reclassify-unverified")
def reclassify_unverified_transactions(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict[str, int]:
    """Re-run ML classifier and user merchant rules on transactions not manually overridden."""
    is_demo = current_user.active_data_mode == "demo"
    all_categories = list(db.scalars(select(Category)).all())
    categories_by_slug = {c.slug: c for c in all_categories}
    category_id_to_slug = {c.id: c.slug for c in all_categories}
    user_rules = list(
        db.scalars(select(UserMerchantRule).where(UserMerchantRule.user_id == current_user.id)).all()
    )

    txs = db.scalars(
        select(Transaction)
        .options(joinedload(Transaction.merchant))
        .where(
            Transaction.user_id == current_user.id,
            Transaction.is_demo == is_demo,
            Transaction.is_category_overridden.is_(False),
        )
    ).all()

    updated = 0
    for tx in txs:
        norm = normalize_merchant(tx.raw_description)
        cls = classify_transaction(
            raw_description=tx.raw_description,
            clean_description=tx.clean_description,
            direction=tx.direction,
            amount=tx.amount,
            normalized_merchant=norm,
            user_rules=user_rules,
            category_id_to_slug=category_id_to_slug,
            day_of_month=tx.txn_date.day,
        )
        cat = categories_by_slug.get(cls.category_slug)
        if cat:
            tx.category_id = cat.id
            tx.predicted_category_id = cat.id
        tx.prediction_confidence = cls.confidence
        tx.txn_type = cls.txn_type
        tx.metadata_json = {
            **(tx.metadata_json or {}),
            "explanation": cls.explanation,
            "ml_model": cls.model_name,
            "top_factors": cls.top_factors,
        }
        updated += 1

    db.commit()
    return {"reclassified_count": updated}
