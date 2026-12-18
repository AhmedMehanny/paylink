from datetime import datetime
from decimal import Decimal

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from src.payments.models import (
    IdempotencyKey,
    Payment,
    PaymentEvent,
    PaymentStatus,
)

# Statuses whose bill amount counts against the daily limit (fees excluded)
_COUNTED = (
    PaymentStatus.FUNDS_HELD,
    PaymentStatus.SENT_TO_BILLER,
    PaymentStatus.UNKNOWN,
    PaymentStatus.COMPLETED,
)


def get_idempotency_key(
    db: Session,
    customer_id: int,
    key_value: str,
):
    return db.scalar(
        select(IdempotencyKey).where(
            IdempotencyKey.customer_id == customer_id,
            IdempotencyKey.key_value == key_value,
        )
    )


def create_idempotency_key(
    db: Session,
    customer_id: int,
    key_value: str,
    fingerprint: str,
    payment_id: int,
):
    record = IdempotencyKey(
        customer_id=customer_id,
        key_value=key_value,
        request_fingerprint=fingerprint,
        payment_id=payment_id,
    )
    db.add(record)
    db.flush()
    return record


def create_payment(db: Session, **fields) -> Payment:
    payment = Payment(**fields)
    db.add(payment)
    db.flush()
    return payment


def get_payment(db: Session, payment_id: int):
    return db.get(Payment, payment_id)



def get_payment_by_external_reference(
    db: Session,
    external_reference: str,
):
    return db.scalar(
        select(Payment)
        .where(Payment.external_reference == external_reference)
        .with_for_update()
        .execution_options(populate_existing=True)
    )



def get_payment_for_update(db: Session, payment_id: int):
    return db.scalar(
        select(Payment)
        .where(Payment.id == payment_id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )


def add_event(
    db: Session,
    payment_id: int,
    from_status: PaymentStatus | None,
    to_status: PaymentStatus,
    reason: str | None,
):
    event = PaymentEvent(
        payment_id=payment_id,
        from_status=from_status,
        to_status=to_status,
        reason=reason,
    )
    db.add(event)
    db.flush()
    return event


def get_events(db: Session, payment_id: int):
    return db.scalars(
        select(PaymentEvent)
        .where(PaymentEvent.payment_id == payment_id)
        .order_by(PaymentEvent.id)
    ).all()


def sum_spent_since(
    db: Session,
    wallet_id: int,
    since: datetime,
    exclude_payment_id: int,
) -> Decimal:
    total = db.scalar(
        select(func.coalesce(func.sum(Payment.bill_amount), 0)).where(
            Payment.wallet_id == wallet_id,
            Payment.created_at >= since,
            Payment.status.in_(_COUNTED),
            Payment.id != exclude_payment_id,
        )
    )
    return Decimal(str(total))


def count_payments_since(
    db: Session,
    wallet_id: int,
    since: datetime,
    exclude_payment_id: int,
) -> int:
    return db.scalar(
        select(func.count(Payment.id)).where(
            Payment.wallet_id == wallet_id,
            Payment.created_at >= since,
            Payment.id != exclude_payment_id,
        )
    )


def get_due_unknown_payments(
    db: Session,
    now: datetime,
    limit: int = 100,
):
    return db.scalars(
        select(Payment)
        .where(
            Payment.status == PaymentStatus.UNKNOWN,
            Payment.next_retry_at.is_not(None),
            Payment.next_retry_at <= now,
        )
        .order_by(Payment.next_retry_at)
        .limit(limit)
    ).all()



def get_stale_sent_payments(
    db: Session,
    cutoff: datetime,
    limit: int = 100,
):
    latest_event_id = (
        select(func.max(PaymentEvent.id))
        .where(PaymentEvent.payment_id == Payment.id)
        .correlate(Payment)
        .scalar_subquery()
    )

    return db.scalars(
        select(Payment)
        .join(PaymentEvent, PaymentEvent.id == latest_event_id)
        .where(
            Payment.status == PaymentStatus.SENT_TO_BILLER,
            PaymentEvent.to_status == PaymentStatus.SENT_TO_BILLER,
            PaymentEvent.created_at <= cutoff,
        )
        .order_by(PaymentEvent.created_at)
        .limit(limit)
    ).all()