from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from src.accounts.exceptions import (
    CustomerAlreadyExistsError,
    CustomerNotFoundError,
    WalletNotFoundError,
)
from src.accounts.schemas import (
    CustomerCreate,
    CustomerResponse,
    WalletBalanceResponse,
)
from src.accounts.service import (
    get_customer,
    get_wallet_balance,
    register_customer,
)
from src.shared.database import get_db

router = APIRouter(prefix="/accounts", tags=["Accounts"])


@router.post(
    "/register",
    response_model=CustomerResponse,
    status_code=status.HTTP_201_CREATED,
)
def register(
    data: CustomerCreate,
    db: Annotated[Session, Depends(get_db)],
):
    try:
        return register_customer(db, data)
    except CustomerAlreadyExistsError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc


@router.get("/{customer_id}", response_model=CustomerResponse)
def customer_details(
    customer_id: int,
    db: Annotated[Session, Depends(get_db)],
):
    try:
        return get_customer(db, customer_id)
    except CustomerNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.get(
    "/{customer_id}/balance",
    response_model=WalletBalanceResponse,
)
def wallet_balance(
    customer_id: int,
    db: Annotated[Session, Depends(get_db)],
):
    try:
        return get_wallet_balance(db, customer_id)
    except WalletNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc