import logging
import os
from collections.abc import Mapping
from datetime import UTC, datetime, timedelta
from typing import Protocol

from sqlalchemy import select
from sqlalchemy.orm import Session

from src.notifications.models import (
    Notification,
    NotificationAttempt,
    NotificationAttemptStatus,
    NotificationChannel,
    NotificationStatus,
)
from src.payments.models import Payment, PaymentStatus

logger = logging.getLogger(__name__)

MAX_RETRIES = 3
DEFAULT_RETRY_INTERVAL_SECONDS = 60
DEFAULT_BILLER_NAME = os.getenv("NOTIFICATION_MOCK_BILLER_NAME", "Mock Biller")
RETRY_INTERVAL_SECONDS = int(
    os.getenv(
        "NOTIFICATION_RETRY_INTERVAL_SECONDS",
        str(DEFAULT_RETRY_INTERVAL_SECONDS),
    )
)


class NotificationSender(Protocol):
    def send(self, notification: Notification) -> None: ...


def enqueue_payment_notifications(
    db: Session,
    payment: Payment,
    *,
    outcome: PaymentStatus,
    biller_name: str,
) -> list[Notification]:
    """Persist one pending notification per independent delivery channel."""
    if outcome not in (
        PaymentStatus.COMPLETED,
        PaymentStatus.FAILED,
        PaymentStatus.UNKNOWN,
):
        raise ValueError(
            "Notifications can only be queued for completed, failed, "
            "or unknown payments"
    )

    existing = db.scalars(
        select(Notification).where(
            Notification.payment_id == payment.id,
            Notification.outcome == outcome.value,
        )
    ).all()
    existing_channels = {item.channel for item in existing}

    message = _payment_message(payment, outcome, biller_name)
    queued = list(existing)
    for channel in NotificationChannel:
        if channel in existing_channels:
            continue
        notification = Notification(
            payment_id=payment.id,
            customer_id=payment.customer_id,
            outcome=outcome.value,
            channel=channel,
            message=message,
        )
        db.add(notification)
        queued.append(notification)

    db.flush()
    return queued


def process_due_notifications(
    db: Session,
    senders: Mapping[NotificationChannel, NotificationSender],
    *,
    now: datetime | None = None,
    retry_interval: timedelta | None = None,
) -> list[Notification]:
    """Attempt pending messages independently and persist every outcome."""
    current_time = _as_utc(now or datetime.now(UTC))
    interval = retry_interval or timedelta(seconds=RETRY_INTERVAL_SECONDS)
    due = db.scalars(
        select(Notification)
        .where(
            Notification.status == NotificationStatus.PENDING,
            (Notification.next_attempt_at.is_(None))
            | (Notification.next_attempt_at <= current_time),
        )
        .order_by(Notification.id)
    ).all()

    for notification in due:
        _attempt_delivery(db, notification, senders.get(notification.channel), current_time, interval)

    db.commit()
    return due


def get_payment_notifications(db: Session, payment_id: int) -> list[Notification]:
    return db.scalars(
        select(Notification)
        .where(Notification.payment_id == payment_id)
        .order_by(Notification.created_at, Notification.id)
    ).all()


def _attempt_delivery(
    db: Session,
    notification: Notification,
    sender: NotificationSender | None,
    attempted_at: datetime,
    retry_interval: timedelta,
) -> None:
    next_attempt = notification.attempt_count + 1
    error_message = None
    try:
        if sender is None:
            raise RuntimeError(f"No sender configured for {notification.channel.value}")
        sender.send(notification)
    except Exception as exc:  # noqa: BLE001 - provider failures are isolated by channel.
        error_message = str(exc)[:255]
        notification.attempt_count = next_attempt
        notification.next_attempt_at = None
        if next_attempt > MAX_RETRIES:
            notification.status = NotificationStatus.UNDELIVERED
        else:
            notification.next_attempt_at = attempted_at + retry_interval
        attempt_status = NotificationAttemptStatus.FAILED
        logger.warning(
            "Notification %s attempt %s failed: %s",
            notification.id,
            next_attempt,
            error_message,
        )
    else:
        notification.attempt_count = next_attempt
        notification.status = NotificationStatus.SENT
        notification.next_attempt_at = None
        attempt_status = NotificationAttemptStatus.SENT

    db.add(
        NotificationAttempt(
            notification_id=notification.id,
            attempt_number=next_attempt,
            status=attempt_status,
            attempted_at=attempted_at,
            error_message=error_message,
        )
    )


def _payment_message(
    payment: Payment,
    outcome: PaymentStatus,
    biller_name: str,
) -> str:
    reference = payment.external_reference
    amount = f"{payment.total_amount:.2f} EGP"
    if outcome == PaymentStatus.UNKNOWN:
        return (
            f"Your {biller_name} payment of {amount} is being processed. "
            f"The amount remains held. Reference: {reference}."
        )
    if outcome == PaymentStatus.COMPLETED:
        return (
            f"Your {biller_name} payment of {amount} is complete. "
            f"Reference: {reference}."
        )

    reason = payment.failure_reason or "The biller could not process the payment"
    return (
        f"Your {biller_name} payment of {amount} failed: {reason}. "
        f"The held amount was released. Reference: {reference}."
    )


def _as_utc(value: datetime) -> datetime:
    if value.tzinfo is None:
        return value.replace(tzinfo=UTC)
    return value.astimezone(UTC)
