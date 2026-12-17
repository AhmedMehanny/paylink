
from decimal import Decimal

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from src.accounts.models import (
    Agent,
    AgentLedgerEntry,
    AgentLedgerEntryType,
    AgentWallet,
    Customer,
    Hold,
    HoldStatus,
    LedgerEntry,
    LedgerEntryType,
    Wallet,
)


def get_customer_by_mobile(db: Session, mobile_number: str):
    return db.scalar(
        select(Customer).where(Customer.mobile_number == mobile_number)
    )


def get_customer_by_national_id(db: Session, national_id: str):
    return db.scalar(
        select(Customer).where(Customer.national_id == national_id)
    )


def create_customer(
    db: Session,
    full_name: str,
    mobile_number: str,
    national_id: str,
):
    customer = Customer(
        full_name=full_name,
        mobile_number=mobile_number,
        national_id=national_id,
    )
    db.add(customer)
    db.flush()

    wallet = Wallet(customer_id=customer.id)
    db.add(wallet)
    db.flush()

    return customer


def get_wallet_by_customer_id(db: Session, customer_id: int):
    return db.scalar(
        select(Wallet).where(Wallet.customer_id == customer_id)
    )


def get_wallet_balances(db: Session, wallet_id: int):
    credits = db.scalar(
        select(func.coalesce(func.sum(LedgerEntry.amount), 0)).where(
            LedgerEntry.wallet_id == wallet_id,
            LedgerEntry.entry_type == LedgerEntryType.CREDIT,
        )
    )

    debits = db.scalar(
        select(func.coalesce(func.sum(LedgerEntry.amount), 0)).where(
            LedgerEntry.wallet_id == wallet_id,
            LedgerEntry.entry_type == LedgerEntryType.DEBIT,
        )
    )

    held = db.scalar(
        select(func.coalesce(func.sum(Hold.amount), 0)).where(
            Hold.wallet_id == wallet_id,
            Hold.status == HoldStatus.ACTIVE,
        )
    )

    held = Decimal(str(held))
    available = Decimal(str(credits)) - Decimal(str(debits)) - held

    return {
        "available_balance": available,
        "held_balance": held,
    }


def get_transaction_history(db: Session, wallet_id: int):
    from src.payments.models import Payment

    rows = db.execute(
        select(LedgerEntry, Payment.status)
        .outerjoin(Hold, LedgerEntry.hold_id == Hold.id)
        .outerjoin(Payment, Payment.hold_id == Hold.id)
        .where(LedgerEntry.wallet_id == wallet_id)
        .order_by(
            LedgerEntry.created_at.desc(),
            LedgerEntry.id.desc(),
        )
    ).all()

    result = []

    for entry, payment_status in rows:
        entry_type = entry.entry_type.value

        if entry.entry_type == LedgerEntryType.CREDIT:
            transaction_type = "TopUp"
        elif entry.entry_type == LedgerEntryType.DEBIT:
            transaction_type = "BillPayment"
        else:
            transaction_type = "PaymentRelease"

        result.append({
            "id": entry.id,
            "entry_type": entry_type,
            "transaction_type": transaction_type,
            "amount": entry.amount,
            "created_at": entry.created_at,
            "payment_status": (
                payment_status.value if payment_status else None
            ),
        })

    return result


def get_agent(db: Session, agent_id: int):
    return db.get(Agent, agent_id)


# --------------------------------------------------
# Agent wallet and commission ledger
# --------------------------------------------------

def get_agent_wallet(db: Session, agent_id: int):
    return db.scalar(
        select(AgentWallet).where(AgentWallet.agent_id == agent_id)
    )


def get_or_create_agent_wallet(db: Session, agent_id: int):
    wallet = get_agent_wallet(db, agent_id)

    if wallet is not None:
        return wallet

    wallet = AgentWallet(agent_id=agent_id)
    db.add(wallet)
    db.flush()

    return wallet


def get_agent_wallet_balance(db: Session, agent_wallet_id: int) -> Decimal:
    balance = db.scalar(
        select(
            func.coalesce(func.sum(AgentLedgerEntry.amount), 0)
        ).where(
            AgentLedgerEntry.agent_wallet_id == agent_wallet_id,
            AgentLedgerEntry.entry_type == AgentLedgerEntryType.COMMISSION,
        )
    )

    return Decimal(str(balance))


def get_agent_commission_entry(db: Session, payment_id: int):
    return db.scalar(
        select(AgentLedgerEntry).where(
            AgentLedgerEntry.payment_id == payment_id
        )
    )


def create_agent_commission_entry(
    db: Session,
    agent_id: int,
    payment_id: int,
    amount: Decimal,
):
    if amount <= Decimal("0.00"):
        return None

    existing = get_agent_commission_entry(db, payment_id)

    if existing is not None:
        return existing

    wallet = get_or_create_agent_wallet(db, agent_id)

    entry = AgentLedgerEntry(
        agent_wallet_id=wallet.id,
        payment_id=payment_id,
        entry_type=AgentLedgerEntryType.COMMISSION,
        amount=amount,
    )

    db.add(entry)
    db.flush()

    return entry


# --------------------------------------------------
# Customer wallet ledger
# --------------------------------------------------

def create_ledger_entry(
    db: Session,
    wallet_id: int,
    amount: Decimal,
):
    entry = LedgerEntry(
        wallet_id=wallet_id,
        entry_type=LedgerEntryType.CREDIT,
        amount=amount,
    )

    db.add(entry)
    db.flush()

    return entry


def get_wallet_by_customer_id_for_update(db: Session, customer_id: int):
    return db.scalar(
        select(Wallet)
        .where(Wallet.customer_id == customer_id)
        .with_for_update()
    )


def create_hold(db: Session, wallet_id: int, amount: Decimal):
    hold = Hold(
        wallet_id=wallet_id,
        amount=amount,
        status=HoldStatus.ACTIVE,
    )

    db.add(hold)
    db.flush()

    return hold


def get_hold(db: Session, hold_id: int):
    return db.get(Hold, hold_id)


def get_hold_for_update(db: Session, hold_id: int):
    return db.scalar(
        select(Hold)
        .where(Hold.id == hold_id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )


def get_wallet_by_id_for_update(db: Session, wallet_id: int):
    return db.scalar(
        select(Wallet)
        .where(Wallet.id == wallet_id)
        .with_for_update()
    )


def create_debit_ledger_entry(
    db: Session,
    wallet_id: int,
    amount: Decimal,
    hold_id: int | None = None,
):
    entry = LedgerEntry(
        wallet_id=wallet_id,
        hold_id=hold_id,
        entry_type=LedgerEntryType.DEBIT,
        amount=amount,
    )

    db.add(entry)
    db.flush()

    return entry


def create_release_ledger_entry(
    db: Session,
    wallet_id: int,
    amount: Decimal,
    hold_id: int | None = None,
):
    entry = LedgerEntry(
        wallet_id=wallet_id,
        hold_id=hold_id,
        entry_type=LedgerEntryType.RELEASE,
        amount=amount,
    )

    db.add(entry)
    db.flush()

    return entry
