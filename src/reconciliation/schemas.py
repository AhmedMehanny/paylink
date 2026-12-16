from datetime import datetime
from decimal import Decimal

from pydantic import BaseModel, ConfigDict, Field, field_validator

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
    reviewer: str = Field(min_length=1)
    reason: str = Field(min_length=1)

    @field_validator("reviewer", "reason")
    @classmethod
    def values_must_not_be_blank(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("This field is required")
        return value


class SettlementUploadSummary(BaseModel):
    settlement_id: int
    counts_by_result: dict[str, int]
    automatic_changes: int


class ReconciliationReportItem(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    external_reference: str
    result: ReconciliationResult
    expected_amount: Decimal | None
    file_amount: Decimal | None
    discrepancy_reason: str | None
    review_status: ReviewStatus


class ReviewResponse(BaseModel):
    id: int
    review_status: ReviewStatus
    reviewed_by: str
    reviewed_reason: str
    reviewed_at: datetime
