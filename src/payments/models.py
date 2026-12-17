from abc import ABC
from collections.abc import Mapping
from datetime import UTC, datetime
from decimal import Decimal
from enum import Enum
from typing import TYPE_CHECKING

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Numeric,
    String,
    UniqueConstraint,
)
from sqlalchemy import Enum as SQLAlchemyEnum
from sqlalchemy.orm import Mapped, mapped_column, relationship

from src.payments.exceptions import InvalidPaymentTransitionError
from src.shared.database import Base

if TYPE_CHECKING:
    from src.accounts.models import Agent

def utcnow() -> datetime:
    return datetime.now(UTC)


class PaymentStatus(str, Enum):
    INITIATED = "Initiated"
    FUNDS_HELD = "FundsHeld"
    REJECTED = "Rejected"
    SENT_TO_BILLER = "SentToBiller"
    COMPLETED = "Completed"
    FAILED = "Failed"
    UNKNOWN = "Unknown"
    REFUNDED = "Refunded"


payment_status_enum = SQLAlchemyEnum(PaymentStatus, name="payment_status")


class Payment(Base):
    __tablename__ = "payments"

    __table_args__ = (
        CheckConstraint("bill_amount > 0", name="ck_payment_bill_positive"),
        CheckConstraint("fee_amount >= 0", name="ck_payment_fee_non_negative"),
        CheckConstraint(
            "total_amount = bill_amount + fee_amount",
            name="ck_payment_total_matches",
        ),
        Index("ix_payments_wallet_created", "wallet_id", "created_at"),
    )

    id: Mapped[int] = mapped_column(primary_key=True, index=True)

    customer_id: Mapped[int] = mapped_column(
        ForeignKey("customers.id"), nullable=False
    )
    wallet_id: Mapped[int] = mapped_column(
        ForeignKey("wallets.id"), nullable=False
    )

    agent_id: Mapped[int | None] = mapped_column(
        ForeignKey("agents.id"), nullable=True, index=True
    )

    # Hold lives in accounts; we point to it instead of changing its table.
    hold_id: Mapped[int | None] = mapped_column(
        ForeignKey("holds.id"), unique=True, nullable=True
    )

    biller: Mapped[str] = mapped_column(String(20), nullable=False)
    subscriber_number: Mapped[str] = mapped_column(String(30), nullable=False)

    bill_amount: Mapped[Decimal] = mapped_column(
        Numeric(12, 2), nullable=False
    )
    fee_amount: Mapped[Decimal] = mapped_column(
        Numeric(12, 2), default=Decimal("0.00"), nullable=False
    )
    commission_amount: Mapped[Decimal] = mapped_column(
        Numeric(12, 2), default=Decimal("0.00"), nullable=False
    )
    total_amount: Mapped[Decimal] = mapped_column(
        Numeric(12, 2), nullable=False
    )

    status: Mapped[PaymentStatus] = mapped_column(
        payment_status_enum,
        default=PaymentStatus.INITIATED,
        nullable=False,
    )

    external_reference: Mapped[str] = mapped_column(
        String(64), unique=True, nullable=False
    )
    failure_reason: Mapped[str | None] = mapped_column(String(255))
    error_code: Mapped[str | None] = mapped_column(String(50))

    retry_count: Mapped[int] = mapped_column(default=0, nullable=False)
    next_retry_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True)
    )

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, nullable=False
    )
    completed_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True)
    )

    events: Mapped[list["PaymentEvent"]] = relationship(
        back_populates="payment",
        order_by="PaymentEvent.id",
    )

    agent: Mapped["Agent | None"] = relationship()


class PaymentEvent(Base):
    __tablename__ = "payment_events"

    id: Mapped[int] = mapped_column(primary_key=True, index=True)

    payment_id: Mapped[int] = mapped_column(
        ForeignKey("payments.id"), nullable=False, index=True
    )

    from_status: Mapped[PaymentStatus | None] = mapped_column(
        payment_status_enum, nullable=True
    )
    to_status: Mapped[PaymentStatus] = mapped_column(
        payment_status_enum, nullable=False
    )

    reason: Mapped[str | None] = mapped_column(String(255))

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, nullable=False
    )

    payment: Mapped["Payment"] = relationship(back_populates="events")


class IdempotencyKey(Base):
    __tablename__ = "idempotency_keys"

    __table_args__ = (
        UniqueConstraint(
            "customer_id",
            "key_value",
            name="uq_idem_customer_key",
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True)

    customer_id: Mapped[int] = mapped_column(
        ForeignKey("customers.id"), nullable=False
    )

    key_value: Mapped[str] = mapped_column(String(100), nullable=False)
    request_fingerprint: Mapped[str] = mapped_column(String(64), nullable=False)

    payment_id: Mapped[int | None] = mapped_column(
        ForeignKey("payments.id"), unique=True, nullable=True
    )

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, nullable=False
    )


# ----------------------------------------------------------------
# Payment state machine (State pattern)
# ----------------------------------------------------------------

S = PaymentStatus


class PaymentState(ABC):
    status: PaymentStatus
    allowed_next: frozenset[PaymentStatus] = frozenset()

    @property
    def is_final(self) -> bool:
        return not self.allowed_next

    def can_transition_to(self, target: PaymentStatus) -> bool:
        return target in self.allowed_next


class InitiatedState(PaymentState):
    status = S.INITIATED
    allowed_next = frozenset({S.FUNDS_HELD, S.REJECTED})


class FundsHeldState(PaymentState):
    status = S.FUNDS_HELD
    allowed_next = frozenset({S.SENT_TO_BILLER, S.FAILED})


class SentToBillerState(PaymentState):
    status = S.SENT_TO_BILLER
    allowed_next = frozenset({S.COMPLETED, S.FAILED, S.UNKNOWN})


class UnknownState(PaymentState):
    status = S.UNKNOWN
    allowed_next = frozenset({S.COMPLETED, S.FAILED, S.SENT_TO_BILLER})


class CompletedState(PaymentState):
    status = S.COMPLETED
    allowed_next = frozenset({S.REFUNDED})


class RejectedState(PaymentState):
    status = S.REJECTED


class FailedState(PaymentState):
    status = S.FAILED
    allowed_next = frozenset({S.REFUNDED})


class RefundedState(PaymentState):
    status = S.REFUNDED


_STATES: Mapping[PaymentStatus, PaymentState] = {
    state.status: state
    for state in (
        InitiatedState(),
        FundsHeldState(),
        SentToBillerState(),
        UnknownState(),
        CompletedState(),
        RejectedState(),
        FailedState(),
        RefundedState(),
    )
}

_SETS_COMPLETED_AT = {S.COMPLETED, S.FAILED, S.REJECTED}


def get_state(status: PaymentStatus) -> PaymentState:
    return _STATES[status]


def apply_transition(payment: Payment, target: PaymentStatus) -> PaymentStatus:
    """Validate and apply a transition. Returns the previous status."""
    current = payment.status

    if not get_state(current).can_transition_to(target):
        raise InvalidPaymentTransitionError(
            f"Cannot move payment from {current.value} to {target.value}"
        )

    payment.status = target

    if target in _SETS_COMPLETED_AT:
        payment.completed_at = utcnow()

    return current
