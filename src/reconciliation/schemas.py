from datetime import datetime
from decimal import Decimal

from pydantic import BaseModel, ConfigDict

from src.reconciliation.models import ReconciliationResult, ReviewStatus


class SettlementRecordInput(BaseModel):
    external_reference: str
    amount: Decimal
    transaction_date: datetime


class ReconciliationDecision(BaseModel):
    payment_id: int | None
    external_reference: str
    result: ReconciliationResult
    discrepancy_reason: str | None = None


class ReviewRequest(BaseModel):
    reviewer: str
    reason: str


class ReconciliationReportItem(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    external_reference: str
    result: ReconciliationResult
    expected_amount: Decimal | None
    file_amount: Decimal | None
    discrepancy_reason: str | None
    review_status: ReviewStatus
