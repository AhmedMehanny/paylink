from datetime import datetime
from decimal import Decimal
from enum import Enum

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    Numeric,
    String,
    UniqueConstraint,
    func,
)
from sqlalchemy import (
    Enum as SQLAlchemyEnum,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from src.shared.database import Base


class WalletTier(str, Enum):
    BASIC = "Basic"
    VERIFIED = "Verified"


class WalletStatus(str, Enum):
    ACTIVE = "Active"
    BLOCKED = "Blocked"


class LedgerEntryType(str, Enum):
    CREDIT = "Credit"
    DEBIT = "Debit"
    RELEASE = "Release"


class HoldStatus(str, Enum):
    ACTIVE = "Active"
    CAPTURED = "Captured"
    RELEASED = "Released"


class Customer(Base):
    __tablename__ = "customers"

    id: Mapped[int] = mapped_column(primary_key=True, index=True)
    full_name: Mapped[str] = mapped_column(String(150), nullable=False)
    mobile_number: Mapped[str] = mapped_column(
        String(11), unique=True, nullable=False
    )
    national_id: Mapped[str] = mapped_column(
        String(14), unique=True, nullable=False
    )

    wallet: Mapped["Wallet"] = relationship(
        back_populates="customer",
        uselist=False,
        cascade="all, delete-orphan",
    )


class Wallet(Base):
    __tablename__ = "wallets"

    __table_args__ = (
        UniqueConstraint("customer_id", name="uq_wallet_customer"),
    )

    id: Mapped[int] = mapped_column(primary_key=True, index=True)
    customer_id: Mapped[int] = mapped_column(
        ForeignKey("customers.id"), nullable=False
    )

    tier: Mapped[WalletTier] = mapped_column(
        SQLAlchemyEnum(WalletTier), default=WalletTier.BASIC, nullable=False
    )
    status: Mapped[WalletStatus] = mapped_column(
        SQLAlchemyEnum(WalletStatus),
        default=WalletStatus.ACTIVE,
        nullable=False,
    )

    customer: Mapped["Customer"] = relationship(back_populates="wallet")
    ledger_entries: Mapped[list["LedgerEntry"]] = relationship(
        back_populates="wallet"
    )
    holds: Mapped[list["Hold"]] = relationship(back_populates="wallet")


class LedgerEntry(Base):
    __tablename__ = "ledger_entries"

    __table_args__ = (
        CheckConstraint("amount > 0", name="ck_ledger_amount_positive"),
    )

    id: Mapped[int] = mapped_column(primary_key=True, index=True)

    wallet_id: Mapped[int] = mapped_column(
        ForeignKey("wallets.id"), nullable=False
    )

    # Links payment-related ledger entries to their wallet hold.
    # Top-up entries can leave this field NULL.
    hold_id: Mapped[int | None] = mapped_column(
        ForeignKey("holds.id"),
        nullable=True,
        index=True,
    )

    entry_type: Mapped[LedgerEntryType] = mapped_column(
        SQLAlchemyEnum(LedgerEntryType), nullable=False
    )

    amount: Mapped[Decimal] = mapped_column(
        Numeric(12, 2), nullable=False
    )

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )

    wallet: Mapped["Wallet"] = relationship(back_populates="ledger_entries")


class Hold(Base):
    __tablename__ = "holds"

    __table_args__ = (
        CheckConstraint("amount > 0", name="ck_hold_amount_positive"),
    )

    id: Mapped[int] = mapped_column(primary_key=True, index=True)

    wallet_id: Mapped[int] = mapped_column(
        ForeignKey("wallets.id"), nullable=False
    )

    amount: Mapped[Decimal] = mapped_column(
        Numeric(12, 2), nullable=False
    )

    status: Mapped[HoldStatus] = mapped_column(
        SQLAlchemyEnum(HoldStatus),
        default=HoldStatus.ACTIVE,
        nullable=False,
    )

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )

    wallet: Mapped["Wallet"] = relationship(back_populates="holds")


class Agent(Base):
    __tablename__ = "agents"

    id: Mapped[int] = mapped_column(primary_key=True, index=True)
    full_name: Mapped[str] = mapped_column(String(150), nullable=False)

    is_active: Mapped[bool] = mapped_column(
        default=True,
        nullable=False,
    )