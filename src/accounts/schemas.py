import re
from datetime import datetime
from decimal import Decimal
from typing import Literal

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    field_validator,
    model_validator,
)


class CustomerCreate(BaseModel):
    full_name: str = Field(min_length=2, max_length=150)
    mobile_number: str
    national_id: str

    @field_validator("mobile_number")
    @classmethod
    def validate_mobile(cls, value: str):
        if not re.fullmatch(r"01[0125]\d{8}", value):
            raise ValueError("Invalid Egyptian mobile number")
        return value

    @field_validator("national_id")
    @classmethod
    def validate_national_id(cls, value: str):
        if not re.fullmatch(r"\d{14}", value):
            raise ValueError("National ID must contain 14 digits")
        return value


class CustomerResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    full_name: str
    mobile_number: str
    national_id: str


class WalletBalanceResponse(BaseModel):
    available_balance: Decimal
    held_balance: Decimal


class KYCVerificationRequest(BaseModel):
    full_name: str = Field(min_length=2, max_length=150)
    national_id: str

    @field_validator("national_id")
    @classmethod
    def validate_national_id(cls, value: str):
        if not re.fullmatch(r"\d{14}", value):
            raise ValueError("National ID must contain 14 digits")
        return value


class KYCVerificationResponse(BaseModel):
    message: str
    tier: str
    daily_spending_limit: Decimal


class TopUpRequest(BaseModel):
    amount: Decimal = Field(
        gt=0,
        max_digits=12,
        decimal_places=2,
    )
    channel: Literal["simulated_card", "agent_cash"]
    agent_id: int | None = None

    @model_validator(mode="after")
    def validate_agent(self):
        if self.channel == "agent_cash" and self.agent_id is None:
            raise ValueError("Agent ID is required for agent cash top-up")

        if self.channel == "simulated_card" and self.agent_id is not None:
            raise ValueError("Agent ID is not allowed for simulated card")

        return self


class TopUpResponse(BaseModel):
    message: str
    transaction_id: int
    amount: Decimal
    channel: str
    available_balance: Decimal
    created_at: datetime


class TransactionHistoryResponse(BaseModel):
    id: int
    entry_type: str
    transaction_type: str
    amount: Decimal
    created_at: datetime
    payment_status: str | None = None

    model_config = ConfigDict(from_attributes=True)