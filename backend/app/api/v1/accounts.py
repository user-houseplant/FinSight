from decimal import Decimal
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import get_current_user
from app.core.database import get_db
from app.models.user import Account, User
from app.schemas.account import (
    AccountCreateRequest,
    AccountListResponse,
    AccountResponse,
    AccountUpdateRequest,
)

router = APIRouter(prefix="/accounts", tags=["accounts"])


def _is_demo_mode(user: User) -> bool:
    return user.active_data_mode == "demo"


def _get_owned_account(db: Session, user: User, account_id: UUID) -> Account:
    account = db.scalar(
        select(Account).where(
            Account.id == account_id,
            Account.user_id == user.id,
            Account.is_demo == _is_demo_mode(user),
        )
    )
    if account is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Account not found")
    return account


@router.get("", response_model=AccountListResponse)
def list_accounts(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> AccountListResponse:
    is_demo = _is_demo_mode(current_user)
    accounts = list(
        db.scalars(
            select(Account)
            .where(Account.user_id == current_user.id, Account.is_demo == is_demo)
            .order_by(Account.created_at.asc())
        ).all()
    )
    total_balance = sum((acc.current_balance for acc in accounts), start=Decimal("0.00"))
    return AccountListResponse(
        accounts=[AccountResponse.model_validate(acc) for acc in accounts],
        total_balance=total_balance,
        currency=current_user.preferred_currency,
        data_mode=current_user.active_data_mode,
    )


@router.post("", response_model=AccountResponse, status_code=status.HTTP_201_CREATED)
def create_account(
    payload: AccountCreateRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> AccountResponse:
    account = Account(
        user_id=current_user.id,
        name=payload.name.strip(),
        account_type=payload.account_type,
        institution=payload.institution.strip() if payload.institution else None,
        currency=payload.currency,
        current_balance=payload.current_balance,
        balance_as_of_date=payload.balance_as_of_date,
        is_demo=_is_demo_mode(current_user),
    )
    db.add(account)
    db.commit()
    db.refresh(account)
    return AccountResponse.model_validate(account)


@router.patch("/{account_id}", response_model=AccountResponse)
def update_account(
    account_id: UUID,
    payload: AccountUpdateRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> AccountResponse:
    account = _get_owned_account(db, current_user, account_id)

    update_data = payload.model_dump(exclude_unset=True)
    for field, value in update_data.items():
        if isinstance(value, str):
            value = value.strip()
        setattr(account, field, value)

    db.commit()
    db.refresh(account)
    return AccountResponse.model_validate(account)


@router.delete("/{account_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_account(
    account_id: UUID,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> None:
    account = _get_owned_account(db, current_user, account_id)
    db.delete(account)
    db.commit()
