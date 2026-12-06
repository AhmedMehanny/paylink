from decimal import Decimal

from fastapi import HTTPException
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from src.accounts import repository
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
from src.accounts.models import WalletStatus, WalletTier
from src.accounts.schemas import CustomerCreate, TopUpRequest


def register_customer(db: Session, data: CustomerCreate):
    if repository.get_customer_by_mobile(db, data.mobile_number):
        raise CustomerAlreadyExistsError("Mobile number already registered")

    if repository.get_customer_by_national_id(db, data.national_id):
        raise CustomerAlreadyExistsError("National ID already registered")

    try:
        customer = repository.create_customer(
            db,
            full_name=data.full_name,
            mobile_number=data.mobile_number,
            national_id=data.national_id,
        )
        db.commit()
        db.refresh(customer)
        return customer
    except IntegrityError:
        db.rollback()
        raise CustomerAlreadyExistsError("Customer already exists")


def get_customer(db: Session, customer_id: int):
    customer = db.get(repository.Customer, customer_id)

    if customer is None:
        raise CustomerNotFoundError("Customer not found")

    return customer


def get_wallet_balance(db: Session, customer_id: int):
    wallet = repository.get_wallet_by_customer_id(db, customer_id)

    if wallet is None:
        raise WalletNotFoundError("Wallet not found")

    return repository.get_wallet_balances(db, wallet.id)


def verify_customer_kyc(db: Session, customer_id: int, data):
    customer = get_customer(db, customer_id)
    wallet = repository.get_wallet_by_customer_id(db, customer_id)

    if wallet is None:
        raise WalletNotFoundError("Wallet not found")

    if wallet.status == WalletStatus.BLOCKED:
        raise WalletBlockedError("Blocked wallet cannot be upgraded")

    if wallet.tier == WalletTier.VERIFIED:
        raise WalletAlreadyVerifiedError("Wallet is already verified")

    # Simulated KYC only: compares submitted data with stored customer data.
    if (
        customer.full_name.strip().casefold()
        != data.full_name.strip().casefold()
        or customer.national_id != data.national_id
    ):
        raise KYCVerificationError("KYC verification failed")

    wallet.tier = WalletTier.VERIFIED
    db.commit()
    db.refresh(wallet)

    return {
        "message": "KYC verification successful",
        "tier": wallet.tier.value,
        "daily_spending_limit": Decimal("30000.00"),
    }

def top_up_wallet(
    db: Session,
    customer_id: int,
    data: TopUpRequest,
):
    customer = get_customer(db, customer_id)

    wallet = repository.get_wallet_by_customer_id(
        db,
        customer.id,
    )

    if wallet is None:
        raise WalletNotFoundError("Wallet not found")

    if wallet.status == WalletStatus.BLOCKED:
        raise WalletBlockedError("Blocked wallet cannot be topped up")

    if data.amount <= 0:
        raise InvalidTopUpError("Top-up amount must be positive")

    if data.channel == "agent_cash":
        agent = repository.get_agent(db, data.agent_id)

        if agent is None or not agent.is_active:
            raise AgentNotFoundError("Agent not found or inactive")

    try:
        entry = repository.create_ledger_entry(
            db,
            wallet_id=wallet.id,
            amount=data.amount,
        )

        db.commit()
        db.refresh(entry)

        balances = repository.get_wallet_balances(db, wallet.id)

        return {
            "message": "Wallet topped up successfully",
            "transaction_id": entry.id,
            "amount": entry.amount,
            "channel": data.channel,
            "available_balance": balances["available_balance"],
            "created_at": entry.created_at,
        }

    except Exception:
        db.rollback()
        raise


def get_customer_transaction_history(db: Session, customer_id: int):
    wallet = repository.get_wallet_by_customer_id(db, customer_id)

    if wallet is None:
        raise HTTPException(
            status_code=404,
            detail="Wallet not found",
        )

    return repository.get_transaction_history(db, wallet.id)