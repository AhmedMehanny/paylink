from typing import Annotated

from fastapi import APIRouter, Depends, Header, HTTPException, status
from sqlalchemy.orm import Session

from src.accounts.exceptions import (
    CustomerNotFoundError,
    WalletBlockedError,
    WalletNotFoundError,
)
from src.billers.gateway import BillerGateway, FakeBillerGateway
from src.payments import service
from src.payments.exceptions import IdempotencyConflictError, PaymentNotFoundError
from src.payments.schemas import (
    PaymentCreate,
    PaymentEventResponse,
    PaymentResponse,
    TopUpNetCallback,
)
from src.shared.database import get_db

router = APIRouter(prefix="/payments", tags=["Payments"])

_gateway = FakeBillerGateway()  # swap for the real biller client later


def get_biller_gateway() -> BillerGateway:
    return _gateway


@router.post("", response_model=PaymentResponse, status_code=status.HTTP_201_CREATED)
def create_payment(
    data: PaymentCreate,
    idempotency_key: Annotated[str, Header(min_length=8, max_length=100)],
    db: Annotated[Session, Depends(get_db)],
    gateway: Annotated[BillerGateway, Depends(get_biller_gateway)],
):
    try:
        return service.initiate_payment(db, data, idempotency_key, gateway)
    except (CustomerNotFoundError, WalletNotFoundError) as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except WalletBlockedError as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc
    except IdempotencyConflictError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@router.post("/retry-unknown", response_model=list[PaymentResponse])
def retry_unknown(
    db: Annotated[Session, Depends(get_db)],
    gateway: Annotated[BillerGateway, Depends(get_biller_gateway)],
):
    return service.retry_unknown_payments(db, gateway)

@router.post("/topupnet/callback")
def topupnet_callback(
    payload: TopUpNetCallback,
    db: Annotated[Session, Depends(get_db)],
):
    try:
        service.process_topupnet_callback(
            db,
            payload.reference,
            payload.status,
        )
        return {"status": "received"}

    except PaymentNotFoundError as exc:
        raise HTTPException(
            status_code=404,
            detail=str(exc),
        ) from exc

@router.get("/{payment_id}", response_model=PaymentResponse)
def payment_details(payment_id: int, db: Annotated[Session, Depends(get_db)]):
    try:
        return service.get_payment(db, payment_id)
    except PaymentNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.get("/{payment_id}/events", response_model=list[PaymentEventResponse])
def payment_events(payment_id: int, db: Annotated[Session, Depends(get_db)]):
    try:
        return service.get_payment_events(db, payment_id)
    except PaymentNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.post("/reconcile-sent", response_model=list[PaymentResponse])
def reconcile_sent(
    db: Annotated[Session, Depends(get_db)],
    gateway: Annotated[BillerGateway, Depends(get_biller_gateway)],
):
    return service.reconcile_sent_payments(db, gateway)
