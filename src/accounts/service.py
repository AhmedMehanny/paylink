from decimal import Decimal

from fastapi import HTTPException
from sqlalchemy.orm import Session

from src.accounts import repository
from src.accounts.exceptions import (
    AgentNotFoundError,
    CustomerAlreadyExistsError,
    CustomerNotFoundError,
    HoldNotFoundError,
    InsufficientFundsError,
    InvalidHoldAmountError,
    InvalidHoldStatusError,
    InvalidTopUpError,
    KYCVerificationError,
    WalletAlreadyVerifiedError,
    WalletBlockedError,
    WalletNotFoundError,
)
from src.accounts.models import HoldStatus, WalletStatus, WalletTier
from src.accounts.schemas import CustomerCreate, TopUpRequest

# --------------------------------------------------
# Customer management
# --------------------------------------------------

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

    except Exception:
        db.rollback()
        raise


def get_customer(db: Session, customer_id: int):
    customer = db.get(repository.Customer, customer_id)

    if customer is None:
        raise CustomerNotFoundError("Customer not found")

    return customer


# --------------------------------------------------
# Customer wallet
# --------------------------------------------------

def get_wallet_balance(db: Session, customer_id: int):
    wallet = repository.get_wallet_by_customer_id(db, customer_id)

    if wallet is None:
        raise WalletNotFoundError("Wallet not found")

    return repository.get_wallet_balances(db, wallet.id)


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


# --------------------------------------------------
# KYC verification
# --------------------------------------------------

def verify_customer_kyc(db: Session, customer_id: int, data):
    customer = get_customer(db, customer_id)
    wallet = repository.get_wallet_by_customer_id(db, customer_id)

    if wallet is None:
        raise WalletNotFoundError("Wallet not found")

    if wallet.status == WalletStatus.BLOCKED:
        raise WalletBlockedError("Blocked wallet cannot be upgraded")

    if wallet.tier == WalletTier.VERIFIED:
        raise WalletAlreadyVerifiedError("Wallet is already verified")

    # Simulated KYC: compare submitted data with stored customer data.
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


# --------------------------------------------------
# Agent wallet and commission
# --------------------------------------------------

def get_agent_commission_balance(db: Session, agent_id: int) -> Decimal:
    agent = repository.get_agent(db, agent_id)

    if agent is None:
        raise AgentNotFoundError("Agent not found")

    wallet = repository.get_agent_wallet(db, agent_id)

    if wallet is None:
        return Decimal("0.00")

    return repository.get_agent_wallet_balance(db, wallet.id)


def credit_agent_commission(
    db: Session,
    agent_id: int,
    payment_id: int,
    amount: Decimal,
    commit: bool = False,
):
    """
    Record an agent commission in the agent ledger.

    The caller controls the transaction by default so the commission
    can be committed atomically with the payment completion.
    """
    agent = repository.get_agent(db, agent_id)

    if agent is None:
        raise AgentNotFoundError("Agent not found")

    if amount < Decimal("0.00"):
        raise ValueError("Commission amount cannot be negative")

    try:
        entry = repository.create_agent_commission_entry(
            db=db,
            agent_id=agent_id,
            payment_id=payment_id,
            amount=amount,
        )

        if commit:
            db.commit()

            if entry is not None:
                db.refresh(entry)

        return entry

    except Exception:
        if commit:
            db.rollback()
        raise


# --------------------------------------------------
# Wallet holds
# --------------------------------------------------

def create_wallet_hold(
    db: Session,
    customer_id: int,
    amount: Decimal,
    commit: bool = True,
):
    if amount <= 0:
        raise InvalidHoldAmountError(
            "Hold amount must be positive"
        )

    try:
        wallet = repository.get_wallet_by_customer_id_for_update(
            db,
            customer_id,
        )

        if wallet is None:
            raise WalletNotFoundError("Wallet not found")

        if wallet.status == WalletStatus.BLOCKED:
            raise WalletBlockedError(
                "Blocked wallet cannot reserve funds"
            )

        balances = repository.get_wallet_balances(
            db,
            wallet.id,
        )

        if balances["available_balance"] < amount:
            raise InsufficientFundsError(
                "Insufficient available balance"
            )

        hold = repository.create_hold(
            db,
            wallet_id=wallet.id,
            amount=amount,
        )

        if commit:
            db.commit()
            db.refresh(hold)

        return hold

    except Exception:
        if commit:
            db.rollback()
        raise


def capture_wallet_hold(
    db: Session,
    hold_id: int,
    commit: bool = True,
):
    try:
        hold = repository.get_hold(db, hold_id)

        if hold is None:
            raise HoldNotFoundError("Hold not found")

        wallet = repository.get_wallet_by_id_for_update(
            db,
            hold.wallet_id,
        )

        if wallet is None:
            raise WalletNotFoundError("Wallet not found")

        hold = repository.get_hold_for_update(db, hold_id)

        if hold is None:
            raise HoldNotFoundError("Hold not found")

        if hold.status != HoldStatus.ACTIVE:
            raise InvalidHoldStatusError(
                "Only active holds can be captured"
            )

        debit = repository.create_debit_ledger_entry(
            db,
            wallet_id=wallet.id,
            amount=hold.amount,
            hold_id=hold.id,
        )

        hold.status = HoldStatus.CAPTURED

        if commit:
            db.commit()
            db.refresh(hold)
            db.refresh(debit)

        return hold

    except Exception:
        if commit:
            db.rollback()
        raise


def release_wallet_hold(
    db: Session,
    hold_id: int,
    commit: bool = True,
):
    try:
        hold = repository.get_hold(db, hold_id)

        if hold is None:
            raise HoldNotFoundError("Hold not found")

        wallet = repository.get_wallet_by_id_for_update(
            db,
            hold.wallet_id,
        )

        if wallet is None:
            raise WalletNotFoundError("Wallet not found")

        hold = repository.get_hold_for_update(db, hold_id)

        if hold is None:
            raise HoldNotFoundError("Hold not found")

        if hold.status != HoldStatus.ACTIVE:
            raise InvalidHoldStatusError(
                "Only active holds can be released"
            )

        hold.status = HoldStatus.RELEASED

        release_entry = repository.create_release_ledger_entry(
            db,
            wallet_id=wallet.id,
            amount=hold.amount,
            hold_id=hold.id,
        )

        if commit:
            db.commit()
            db.refresh(hold)
            db.refresh(release_entry)

        return hold

    except Exception:
        if commit:
            db.rollback()
        raise
