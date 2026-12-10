import hashlib
import json
from uuid import UUID

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import get_current_user
from app.core.database import get_db
from app.models.ledger import Category, Merchant, Transaction, UserMerchantRule
from app.models.user import Account, UploadBatch, User
from app.schemas.upload import (
    ColumnMappingSchema,
    UploadBatchResponse,
    UploadCommitResponse,
    UploadPreviewResponse,
)
from app.services.categorizer import classify_transaction
from app.services.csv_parser import (
    ColumnMapping,
    infer_column_mapping,
    parse_transactions_from_df,
    read_csv_dataframe,
)
from app.services.merchant_normalizer import normalize_merchant

router = APIRouter(prefix="/uploads", tags=["uploads"])


def _validate_csv_upload(file: UploadFile) -> None:
    filename = (file.filename or "").lower()
    if not filename.endswith(".csv"):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Only .csv bank statement files are supported",
        )


@router.post("/preview", response_model=UploadPreviewResponse)
async def preview_csv(
    file: UploadFile = File(...),
    _current_user: User = Depends(get_current_user),
) -> UploadPreviewResponse:
    _validate_csv_upload(file)
    raw_bytes = await file.read()
    try:
        df, bank_format = read_csv_dataframe(raw_bytes)
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc

    columns = list(df.columns)
    inferred = infer_column_mapping(columns)
    sample_rows = df.head(8).to_dict(orient="records")

    return UploadPreviewResponse(
        filename=file.filename or "statement.csv",
        bank_format=bank_format,
        total_rows=len(df),
        columns=columns,
        inferred_mapping=ColumnMappingSchema(
            date_col=inferred.date_col,
            description_col=inferred.description_col,
            amount_col=inferred.amount_col,
            debit_col=inferred.debit_col,
            credit_col=inferred.credit_col,
            type_col=inferred.type_col,
            balance_col=inferred.balance_col,
        ),
        sample_rows=sample_rows,
    )


@router.post("/commit", response_model=UploadCommitResponse, status_code=status.HTTP_201_CREATED)
async def commit_csv(
    account_id: UUID = Form(...),
    mapping_json: str = Form(...),
    file: UploadFile = File(...),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> UploadCommitResponse:
    _validate_csv_upload(file)
    is_demo = current_user.active_data_mode == "demo"

    account = db.scalar(
        select(Account).where(
            Account.id == account_id,
            Account.user_id == current_user.id,
            Account.is_demo == is_demo,
        )
    )
    if account is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Target account not found")

    try:
        mapping_payload = ColumnMappingSchema.model_validate(json.loads(mapping_json))
    except Exception as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Invalid column mapping JSON") from exc

    raw_bytes = await file.read()
    try:
        df, bank_format = read_csv_dataframe(raw_bytes)
        parsed_rows, warnings = parse_transactions_from_df(
            df=df,
            mapping=ColumnMapping(
                date_col=mapping_payload.date_col,
                description_col=mapping_payload.description_col,
                amount_col=mapping_payload.amount_col,
                debit_col=mapping_payload.debit_col,
                credit_col=mapping_payload.credit_col,
                type_col=mapping_payload.type_col,
                balance_col=mapping_payload.balance_col,
            ),
            user_id=str(current_user.id),
            account_id=str(account.id),
        )
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc

    file_sha = hashlib.sha256(raw_bytes).hexdigest()
    batch = UploadBatch(
        user_id=current_user.id,
        account_id=account.id,
        filename=file.filename or "statement.csv",
        file_sha256=file_sha,
        bank_format=bank_format,
        total_rows=len(df),
        inserted_rows=0,
        duplicate_rows=0,
        status="processing",
        is_demo=is_demo,
    )
    db.add(batch)
    db.flush()

    # Preload lookup caches
    all_categories = list(db.scalars(select(Category)).all())
    categories_by_slug = {c.slug: c for c in all_categories}
    category_id_to_slug = {c.id: c.slug for c in all_categories}

    all_merchants = list(db.scalars(select(Merchant)).all())
    merchants_by_key: dict[str, Merchant] = {m.normalized_key: m for m in all_merchants}
    merchant_fuzzy_cache: dict[str, tuple[str, str | None]] = {
        m.normalized_key: (
            m.canonical_name,
            category_id_to_slug.get(m.default_category_id) if m.default_category_id else None,
        )
        for m in all_merchants
    }

    user_rules = list(
        db.scalars(select(UserMerchantRule).where(UserMerchantRule.user_id == current_user.id)).all()
    )

    candidate_hashes = [r.dedup_hash for r in parsed_rows]
    existing_hashes: set[str] = set()
    if candidate_hashes:
        # Query in chunks of 500 for SQLite parameter limits safety
        for i in range(0, len(candidate_hashes), 500):
            chunk = candidate_hashes[i : i + 500]
            rows = db.scalars(
                select(Transaction.dedup_hash).where(
                    Transaction.user_id == current_user.id,
                    Transaction.dedup_hash.in_(chunk),
                )
            ).all()
            existing_hashes.update(rows)

    inserted = 0
    duplicates = 0
    latest_balance = None
    latest_balance_date = None

    for row in parsed_rows:
        if row.dedup_hash in existing_hashes:
            duplicates += 1
            continue
        existing_hashes.add(row.dedup_hash)

        norm = normalize_merchant(row.raw_description, existing_merchants=merchant_fuzzy_cache)
        merchant = merchants_by_key.get(norm.normalized_key)
        if merchant is None:
            default_cat = categories_by_slug.get(norm.suggested_category_slug or "")
            merchant = Merchant(
                canonical_name=norm.canonical_name,
                normalized_key=norm.normalized_key,
                default_category_id=default_cat.id if default_cat else None,
            )
            db.add(merchant)
            db.flush()
            merchants_by_key[norm.normalized_key] = merchant
            merchant_fuzzy_cache[norm.normalized_key] = (
                merchant.canonical_name,
                norm.suggested_category_slug,
            )

        cls = classify_transaction(
            raw_description=row.raw_description,
            clean_description=norm.clean_description,
            direction=row.direction,
            amount=row.amount,
            normalized_merchant=norm,
            user_rules=user_rules,
            category_id_to_slug=category_id_to_slug,
            day_of_month=row.txn_date.day,
        )
        cat = categories_by_slug.get(cls.category_slug) or categories_by_slug.get("other")

        tx = Transaction(
            user_id=current_user.id,
            account_id=account.id,
            batch_id=batch.id,
            txn_date=row.txn_date,
            raw_description=row.raw_description,
            clean_description=norm.clean_description,
            merchant_id=merchant.id,
            amount=row.amount,
            direction=row.direction,
            txn_type=cls.txn_type,
            category_id=cat.id if cat else None,
            predicted_category_id=cat.id if cat else None,
            prediction_confidence=cls.confidence,
            is_category_overridden=False,
            dedup_hash=row.dedup_hash,
            is_demo=is_demo,
            metadata_json={
                "explanation": cls.explanation,
                "ml_model": cls.model_name,
                "top_factors": cls.top_factors,
                "row_number": row.row_number,
            },
        )
        db.add(tx)
        inserted += 1

        if row.balance is not None and (latest_balance_date is None or row.txn_date >= latest_balance_date):
            latest_balance = row.balance
            latest_balance_date = row.txn_date

    batch.inserted_rows = inserted
    batch.duplicate_rows = duplicates
    batch.status = "completed"
    batch.error_summary = "\n".join(warnings[:20]) if warnings else None

    if latest_balance is not None and (account.balance_as_of_date is None or latest_balance_date >= account.balance_as_of_date):
        account.current_balance = latest_balance
        account.balance_as_of_date = latest_balance_date

    db.commit()

    return UploadCommitResponse(
        batch_id=batch.id,
        filename=batch.filename,
        bank_format=bank_format,
        total_rows=batch.total_rows,
        inserted_rows=inserted,
        duplicate_rows=duplicates,
        skipped_warnings=warnings[:20],
        status=batch.status,
    )


@router.get("", response_model=list[UploadBatchResponse])
def list_upload_batches(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[UploadBatchResponse]:
    is_demo = current_user.active_data_mode == "demo"
    batches = db.scalars(
        select(UploadBatch)
        .where(UploadBatch.user_id == current_user.id, UploadBatch.is_demo == is_demo)
        .order_by(UploadBatch.created_at.desc())
    ).all()
    return [UploadBatchResponse.model_validate(b) for b in batches]


@router.delete("/{batch_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_upload_batch(
    batch_id: UUID,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> None:
    is_demo = current_user.active_data_mode == "demo"
    batch = db.scalar(
        select(UploadBatch).where(
            UploadBatch.id == batch_id,
            UploadBatch.user_id == current_user.id,
            UploadBatch.is_demo == is_demo,
        )
    )
    if batch is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Upload batch not found")
    db.delete(batch)
    db.commit()
