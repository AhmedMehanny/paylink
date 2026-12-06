from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from src.accounts.exceptions import (
    AgentNotFoundError,
    CustomerAlreadyExistsError,
    CustomerNotFoundError,
    InvalidTopUpError,
    KYCVerificationError,
    WalletAlreadyVerifiedError,
    WalletBlockedError,
    WalletNotFoundError,
)
from src.accounts.schemas import (
    CustomerCreate,
    CustomerResponse,
    KYCVerificationRequest,
    KYCVerificationResponse,
    TopUpRequest,
    TopUpResponse,
    TransactionHistoryResponse,
    WalletBalanceResponse,
)
from src.accounts.service import (
    get_customer,
    get_wallet_balance,
    register_customer,
    top_up_wallet,
    verify_customer_kyc,
)
from src.shared.database import get_db

from . import service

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
        raise HTTPException(
            status_code=409,
            detail=str(exc),
        ) from exc


@router.get("/{customer_id}", response_model=CustomerResponse)
def customer_details(
    customer_id: int,
    db: Annotated[Session, Depends(get_db)],
):
    try:
        return get_customer(db, customer_id)
    except CustomerNotFoundError as exc:
        raise HTTPException(
            status_code=404,
            detail=str(exc),
        ) from exc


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
        raise HTTPException(
            status_code=404,
            detail=str(exc),
        ) from exc


@router.post(
    "/{customer_id}/kyc",
    response_model=KYCVerificationResponse,
)
def verify_kyc(
    customer_id: int,
    data: KYCVerificationRequest,
    db: Annotated[Session, Depends(get_db)],
):
    try:
        return verify_customer_kyc(db, customer_id, data)

    except CustomerNotFoundError as exc:
        raise HTTPException(
            status_code=404,
            detail=str(exc),
        ) from exc

    except WalletNotFoundError as exc:
        raise HTTPException(
            status_code=404,
            detail=str(exc),
        ) from exc

    except KYCVerificationError as exc:
        raise HTTPException(
            status_code=400,
            detail=str(exc),
        ) from exc

    except WalletBlockedError as exc:
        raise HTTPException(
            status_code=403,
            detail=str(exc),
        ) from exc

    except WalletAlreadyVerifiedError as exc:
        raise HTTPException(
            status_code=409,
            detail=str(exc),
        ) from exc


@router.post(
    "/{customer_id}/top-up",
    response_model=TopUpResponse,
    status_code=status.HTTP_201_CREATED,
)
def wallet_top_up(
    customer_id: int,
    data: TopUpRequest,
    db: Annotated[Session, Depends(get_db)],
):
    try:
        return top_up_wallet(db, customer_id, data)

    except CustomerNotFoundError as exc:
        raise HTTPException(
            status_code=404,
            detail=str(exc),
        ) from exc

    except WalletNotFoundError as exc:
        raise HTTPException(
            status_code=404,
            detail=str(exc),
        ) from exc

    except AgentNotFoundError as exc:
        raise HTTPException(
            status_code=403,
            detail=str(exc),
        ) from exc

    except WalletBlockedError as exc:
        raise HTTPException(
            status_code=403,
            detail=str(exc),
        ) from exc

    except InvalidTopUpError as exc:
        raise HTTPException(
            status_code=400,
            detail=str(exc),
        ) from exc


@router.get(
    "/{customer_id}/transactions",
    response_model=list[TransactionHistoryResponse],
)
def get_transaction_history(
    customer_id: int,
    db: Annotated[Session, Depends(get_db)],
):
    return service.get_customer_transaction_history(db, customer_id)