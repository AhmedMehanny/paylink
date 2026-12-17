from datetime import date, datetime, time
from typing import Annotated
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile, status
from sqlalchemy.orm import Session

from src.reconciliation import repository
from src.reconciliation.exceptions import (
    InvalidSettlementError,
    ReconciliationItemNotFoundError,
    SettlementAlreadyExistsError,
    SettlementNotFoundError,
)
from src.reconciliation.models import ReconciliationResult
from src.reconciliation.schemas import (
    ReconciliationReportItem,
    ReviewRequest,
    ReviewResponse,
    SettlementUploadSummary,
)
from src.reconciliation.service import (
    get_settlement_report,
    parse_settlement_csv,
    process_settlement,
    review_reconciliation_item,
)
from src.shared.database import get_db

router = APIRouter(prefix="/reconciliation", tags=["reconciliation"])


@router.post(
    "/settlements",
    status_code=status.HTTP_201_CREATED,
    response_model=SettlementUploadSummary,
)
async def upload_settlement(
    file: Annotated[UploadFile, File()],
    biller: Annotated[str, Form()],
    settlement_date: Annotated[date, Form()],
    db: Annotated[Session, Depends(get_db)],
    cutoff: Annotated[str | None, Form()] = None,
    is_complete: Annotated[bool, Form()] = True,
):
    if not biller.strip():
        raise HTTPException(status_code=422, detail="biller is required")

    if cutoff is None:
        cutoff_value = datetime.combine(
            settlement_date,
            time.max,
            tzinfo=ZoneInfo("Africa/Cairo"),
        )
    else:
        try:
            cutoff_value = datetime.fromisoformat(cutoff)
        except ValueError as exc:
            raise HTTPException(
                status_code=422, detail="cutoff must be an ISO datetime"
            ) from exc
        if cutoff_value.tzinfo is None or cutoff_value.utcoffset() is None:
            raise HTTPException(
                status_code=422,
                detail="cutoff must include a timezone offset",
            )

    try:
        rows = parse_settlement_csv(await file.read())
        items = process_settlement(
            db,
            biller=biller.strip(),
            settlement_date=settlement_date,
            cutoff=cutoff_value,
            is_complete=is_complete,
            rows=rows,
        )
    except SettlementAlreadyExistsError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except InvalidSettlementError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc

    settlement_file = repository.get_settlement_file(
        db, biller.strip(), settlement_date
    )
    counts = {result.value: 0 for result in ReconciliationResult}
    for item in items:
        counts[item.result.value] += 1
    automatic_changes = sum(
        counts[result.value]
        for result in (
            ReconciliationResult.AUTO_COMPLETED,
            ReconciliationResult.AUTO_FAILED,
        )
    )
    return SettlementUploadSummary(
        settlement_id=settlement_file.id,
        counts_by_result=counts,
        automatic_changes=automatic_changes,
    )


@router.get(
    "/settlements/{settlement_file_id}/report",
    response_model=list[ReconciliationReportItem],
)
def settlement_report(
    settlement_file_id: int,
    db: Annotated[Session, Depends(get_db)],
):
    try:
        return get_settlement_report(db, settlement_file_id)
    except SettlementNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.post(
    "/items/{item_id}/review",
    response_model=ReviewResponse,
)
def review_item(
    item_id: int,
    request: ReviewRequest,
    db: Annotated[Session, Depends(get_db)],
):
    try:
        return review_reconciliation_item(db, item_id, request)
    except ReconciliationItemNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
