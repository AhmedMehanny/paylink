
from datetime import UTC, datetime, timedelta
from decimal import Decimal

from sqlalchemy import select

from src.accounts import service as accounts_service
from src.accounts.models import LedgerEntry
from src.billers.gateway import FakeBillerGateway
from src.fees import FeeCalculator
from src.notifications.models import (
    Notification,
    NotificationChannel,
    NotificationStatus,
)
from src.notifications.service import (
    _payment_message,
    enqueue_payment_notifications,
    process_due_notifications,
)
from src.payments import service as payment_service
from src.payments.models import PaymentStatus
from src.payments.schemas import PaymentCreate


class RecordingSender:
    def __init__(self, failures: int = 0):
        self.failures = failures
        self.calls = 0
        self.messages = []
        self.recipients = []

    def send(self, notification, recipient):
        self.calls += 1
        self.messages.append(notification.message)
        self.recipients.append(recipient)
        if self.calls <= self.failures:
            raise RuntimeError("provider unavailable")


def create_payment(db, make_customer, gateway=None):
    customer = make_customer("1000.00")
    selected_gateway = gateway or FakeBillerGateway()

    payment = payment_service.initiate_payment(
        db,
        PaymentCreate(
            customer_id=customer.id,
            biller="ElectroCo",
            subscriber_number="01099999999",
            bill_amount=Decimal("350.00"),
        ),
        idempotency_key="notification-test-key-001",
        gateways=lambda biller: selected_gateway,
        calculator=FeeCalculator(),
    )
    return customer, payment


def enqueue(db, payment, outcome, biller_name="ElectroCo"):
    notifications = enqueue_payment_notifications(
        db,
        payment,
        outcome=outcome,
        biller_name=biller_name,
    )
    db.commit()
    return notifications


def test_completed_payment_queues_sms_and_push_with_receipt_details(
    db, make_customer, monkeypatch
):
    monkeypatch.setenv("NOTIFICATION_ENABLED_CHANNELS", "sms,push")
    _customer, payment = create_payment(db, make_customer)

    notifications = enqueue(db, payment, PaymentStatus.COMPLETED)

    assert {item.channel for item in notifications} == {
        NotificationChannel.SMS,
        NotificationChannel.PUSH,
    }
    assert all(item.status == NotificationStatus.PENDING for item in notifications)
    assert all("Mock Biller" not in item.message for item in notifications)
    assert all("your bill payment" in item.message.lower() for item in notifications)
    assert all("352.50 EGP" in item.message for item in notifications)
    assert all(payment.external_reference in item.message for item in notifications)


def test_completed_payment_automatically_queues_notifications(
    db, make_customer, monkeypatch
):
    _customer, payment = create_payment(db, make_customer)
    monkeypatch.setenv("NOTIFICATION_ENABLED_CHANNELS", "sms,push")

    notifications = db.scalars(
        select(Notification).where(Notification.payment_id == payment.id)
    ).all()

    assert payment.status == PaymentStatus.COMPLETED
    assert {item.channel for item in notifications} == {
        NotificationChannel.SMS,
        NotificationChannel.PUSH,
    }
    assert all(item.outcome == PaymentStatus.COMPLETED.value for item in notifications)


def test_failed_payment_automatically_queues_failure_notifications(
    db, make_customer, monkeypatch
):
    monkeypatch.setenv("NOTIFICATION_ENABLED_CHANNELS", "sms,push")
    _customer, payment = create_payment(
        db,
        make_customer,
        FakeBillerGateway(outcome="fail"),
    )

    notifications = db.scalars(
        select(Notification).where(Notification.payment_id == payment.id)
    ).all()

    assert payment.status == PaymentStatus.REFUNDED
    assert {item.channel for item in notifications} == {
        NotificationChannel.SMS,
        NotificationChannel.PUSH,
    }
    assert all(item.outcome == PaymentStatus.FAILED.value for item in notifications)


def test_unknown_payment_notifies_once_after_reentering_unknown(
    db, make_customer, monkeypatch
):
    monkeypatch.setenv("NOTIFICATION_ENABLED_CHANNELS", "sms,push")
    gateway = FakeBillerGateway(
        outcome="timeout",
        processed_on_timeout=False,
    )
    _customer, payment = create_payment(db, make_customer, gateway)

    assert payment.status == PaymentStatus.UNKNOWN

    notifications = db.scalars(
        select(Notification).where(
            Notification.payment_id == payment.id,
            Notification.outcome == PaymentStatus.UNKNOWN.value,
        )
    ).all()

    assert {item.channel for item in notifications} == {
        NotificationChannel.SMS,
        NotificationChannel.PUSH,
    }
    assert all("being processed" in item.message.lower() for item in notifications)
    assert all("remains held" in item.message.lower() for item in notifications)
    assert all("352.50 EGP" in item.message for item in notifications)
    assert all(payment.external_reference in item.message for item in notifications)

    payment_service.retry_unknown_payments(
        db,
        lambda biller: gateway,
        now=datetime.now(UTC) + timedelta(days=1),
    )

    assert payment.status == PaymentStatus.UNKNOWN
    assert [event.to_status for event in payment.events].count(
        PaymentStatus.UNKNOWN
    ) == 2
    assert PaymentStatus.SENT_TO_BILLER in [
        event.to_status for event in payment.events
    ]

    notifications = db.scalars(
        select(Notification).where(
            Notification.payment_id == payment.id,
            Notification.outcome == PaymentStatus.UNKNOWN.value,
        )
    ).all()

    assert {
        channel: sum(item.channel == channel for item in notifications)
        for channel in (NotificationChannel.SMS, NotificationChannel.PUSH)
    } == {
        NotificationChannel.SMS: 1,
        NotificationChannel.PUSH: 1,
    }


def test_failed_payment_message_says_held_amount_was_released(
    db, make_customer, monkeypatch
):
    monkeypatch.setenv("NOTIFICATION_ENABLED_CHANNELS", "sms,push")
    _customer, payment = create_payment(
        db,
        make_customer,
        FakeBillerGateway(outcome="fail"),
    )

    notifications = enqueue(db, payment, PaymentStatus.FAILED)

    assert payment.status == PaymentStatus.REFUNDED
    assert all("released" in item.message.lower() for item in notifications)
    assert all(payment.external_reference in item.message for item in notifications)


def test_one_provider_failure_does_not_block_other_channels_or_change_payment(
    db, make_customer, monkeypatch
):
    monkeypatch.setenv("NOTIFICATION_ENABLED_CHANNELS", "sms,push")
    customer, payment = create_payment(db, make_customer)
    notifications = enqueue(db, payment, PaymentStatus.COMPLETED)

    before_balance = accounts_service.get_wallet_balance(db, customer.id)
    before_ledger = db.scalars(
        select(LedgerEntry).where(
            LedgerEntry.wallet_id == customer.wallet.id
        )
    ).all()
    before_ledger_state = [
        (entry.id, entry.entry_type, entry.amount, entry.hold_id)
        for entry in before_ledger
    ]

    now = datetime(2026, 12, 15, tzinfo=UTC)
    senders = {
        NotificationChannel.SMS: RecordingSender(failures=1),
        NotificationChannel.PUSH: RecordingSender(),
    }

    process_due_notifications(
        db,
        senders,
        now=now,
        retry_interval=timedelta(seconds=30),
    )

    statuses = {item.channel: item.status for item in notifications}
    after_balance = accounts_service.get_wallet_balance(db, customer.id)
    after_ledger = db.scalars(
        select(LedgerEntry).where(
            LedgerEntry.wallet_id == customer.wallet.id
        )
    ).all()

    assert statuses[NotificationChannel.SMS] == NotificationStatus.PENDING
    assert statuses[NotificationChannel.PUSH] == NotificationStatus.SENT
    assert payment.status == PaymentStatus.COMPLETED
    assert after_balance == before_balance
    assert [
        (entry.id, entry.entry_type, entry.amount, entry.hold_id)
        for entry in after_ledger
    ] == before_ledger_state


def test_initial_attempt_plus_three_retries_ends_undelivered_with_history(
    db, make_customer, monkeypatch
):
    monkeypatch.setenv("NOTIFICATION_ENABLED_CHANNELS", "sms,push")
    _customer, payment = create_payment(db, make_customer)

    [sms] = [
        item
        for item in enqueue(db, payment, PaymentStatus.COMPLETED)
        if item.channel == NotificationChannel.SMS
    ]

    sender = RecordingSender(failures=4)
    senders = {
        NotificationChannel.SMS: sender,
        NotificationChannel.PUSH: RecordingSender(),
    }

    start = datetime(2026, 12, 15, tzinfo=UTC)
    interval = timedelta(seconds=17)

    for retry_number in range(4):
        process_due_notifications(
            db,
            senders,
            now=start + retry_number * interval,
            retry_interval=interval,
        )

    db.refresh(sms)
    assert sender.calls == 4
    assert sms.status == NotificationStatus.UNDELIVERED
    assert sms.attempt_count == 4
    assert len(sms.attempts) == 4
    assert [attempt.attempt_number for attempt in sms.attempts] == [1, 2, 3, 4]
    assert all(
        attempt.error_message == "provider unavailable"
        for attempt in sms.attempts
    )


def test_successful_notification_is_not_retried(db, make_customer, monkeypatch):
    monkeypatch.setenv("NOTIFICATION_ENABLED_CHANNELS", "sms,email,push")
    _customer, payment = create_payment(db, make_customer)

    [email] = [
        item
        for item in enqueue(db, payment, PaymentStatus.COMPLETED)
        if item.channel == NotificationChannel.EMAIL
    ]

    sender = RecordingSender()
    senders = {
        NotificationChannel.SMS: RecordingSender(),
        NotificationChannel.EMAIL: sender,
        NotificationChannel.PUSH: RecordingSender(),
    }

    start = datetime(2026, 12, 15, tzinfo=UTC)

    process_due_notifications(db, senders, now=start)
    process_due_notifications(db, senders, now=start + timedelta(days=1))

    db.refresh(email)
    assert sender.calls == 1
    assert email.status == NotificationStatus.SENT
    assert email.attempt_count == 1


def test_default_payment_channels_exclude_email(db, make_customer, monkeypatch):
    monkeypatch.delenv("NOTIFICATION_ENABLED_CHANNELS", raising=False)
    _customer, payment = create_payment(db, make_customer)

    notifications = db.scalars(
        select(Notification).where(Notification.payment_id == payment.id)
    ).all()

    assert {item.channel for item in notifications} == {
        NotificationChannel.SMS,
        NotificationChannel.PUSH,
    }


def test_message_uses_neutral_biller_wording_and_optional_name(
    db, make_customer, monkeypatch
):
    monkeypatch.setenv("NOTIFICATION_ENABLED_CHANNELS", "sms,push")
    _customer, payment = create_payment(db, make_customer)

    neutral = enqueue(db, payment, PaymentStatus.COMPLETED, biller_name=None)
    named = _payment_message(payment, PaymentStatus.COMPLETED, "ElectroCo")

    assert all("Mock Biller" not in item.message for item in neutral)
    assert all("your bill payment" in item.message.lower() for item in neutral)
    assert all("352.50 EGP" in item.message for item in neutral)
    assert all(payment.external_reference in item.message for item in neutral)
    assert "ElectroCo" in named


def test_sms_and_push_use_their_configured_recipients(
    db, make_customer, monkeypatch
):
    monkeypatch.setenv("NOTIFICATION_ENABLED_CHANNELS", "sms,push")
    customer, payment = create_payment(db, make_customer)
    enqueue(db, payment, PaymentStatus.COMPLETED)

    sms_sender = RecordingSender()
    push_sender = RecordingSender()

    process_due_notifications(
        db,
        {
            NotificationChannel.SMS: sms_sender,
            NotificationChannel.PUSH: push_sender,
        },
        now=datetime(2026, 12, 15, tzinfo=UTC),
    )

    assert sms_sender.recipients == [customer.mobile_number]
    assert push_sender.recipients == [str(customer.id)]
