
from datetime import datetime
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

from src.billers.registry import get_biller_names
from src.payments.models import PaymentStatus


class TopUpNetCallback(BaseModel):
    reference: str
    status: Literal["success", "failed"]


class PaymentCreate(BaseModel):
    customer_id: int
    agent_id: int | None = Field(default=None, gt=0)
    biller: str = Field(min_length=1, max_length=20)
    subscriber_number: str = Field(
        min_length=5,
        max_length=30,
        pattern=r"^\d+$",
    )
    bill_amount: Decimal = Field(
        gt=0,
        max_digits=12,
        decimal_places=2,
    )

    @field_validator("biller")
    @classmethod
    def validate_registered_biller(cls, biller: str) -> str:
        if biller not in get_biller_names():
            raise ValueError("Unsupported biller")
        return biller


class PaymentResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    customer_id: int
    biller: str
    subscriber_number: str
    bill_amount: Decimal
    fee_amount: Decimal
    total_amount: Decimal
    status: PaymentStatus
    external_reference: str
    failure_reason: str | None
    error_code: str | None
    retry_count: int
    next_retry_at: datetime | None
    created_at: datetime
    completed_at: datetime | None


class PaymentEventResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    from_status: PaymentStatus | None
    to_status: PaymentStatus
    reason: str | None
    created_at: datetime
