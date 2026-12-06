import re
from decimal import Decimal

from pydantic import BaseModel, ConfigDict, Field, field_validator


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