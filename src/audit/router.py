from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from src.audit import service
from src.audit.schemas import AuditRecordResponse
from src.payments.exceptions import PaymentNotFoundError
from src.shared.database import get_db

router = APIRouter(prefix="/audit", tags=["Audit"])


@router.get("", response_model=list[AuditRecordResponse])
def get_audit_records(
    db: Annotated[Session, Depends(get_db)],
    payment_id: int | None = None,
    account_id: int | None = None,
    limit: Annotated[int, Query(ge=1, le=500)] = 100,
    offset: Annotated[int, Query(ge=0)] = 0,
):
    try:
        return service.list_audit_records(
            db,
            payment_id=payment_id,
            account_id=account_id,
            limit=limit,
            offset=offset,
        )
    except PaymentNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.get("/payments/{payment_id}", response_model=list[AuditRecordResponse])
def get_payment_audit_history(
    payment_id: int,
    db: Annotated[Session, Depends(get_db)],
):
    try:
        return service.list_audit_records(db, payment_id=payment_id)
    except PaymentNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.get("/{audit_id}", response_model=AuditRecordResponse)
def get_audit_record(
    audit_id: int,
    db: Annotated[Session, Depends(get_db)],
):
    record = service.get_audit_record(db, audit_id)
    if record is None:
        raise HTTPException(status_code=404, detail="Audit record not found")
    return record
