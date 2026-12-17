
import uuid
from datetime import UTC, datetime, timedelta
from decimal import Decimal

import pytest
from sqlalchemy import select

from src.accounts import service as accounts_service
from src.billers.gateway import (
    BillerResult,
    BillerStatus,
    BillerTimeoutError,
    FakeBillerGateway,
)
from src.fees import FeeCalculator
from src.payments import service
from src.payments.exceptions import IdempotencyConflictError
from src.payments.models import Payment
from src.payments.models import PaymentStatus as S
from src.payments.schemas import PaymentCreate


def pay(
    db,
    gateway,
    customer,
    amount="100.00",
    key=None,
    subscriber="01099999999",
    biller="ElectroCo",
):
    data = PaymentCreate(
        customer_id=customer.id,
        biller=biller,
        subscriber_number=subscriber,
        bill_amount=Decimal(amount),
    )

    return service.initiate_payment(
        db,
        data,
        key or uuid.uuid4().hex,
        lambda name: gateway,
        FeeCalculator(),
    )


def balances(db, customer):
    return accounts_service.get_wallet_balance(db, customer.id)


def statuses(db, payment):
    return [e.to_status for e in service.get_payment_events(db, payment.id)]


def future(days=1):
    return datetime.now(UTC) + timedelta(days=days)


def gateway_resolver(gateway):
    return lambda biller: gateway


# ---------------------------------------------------------------- lifecycle

def test_successful_payment_lifecycle(db, gateway, make_customer):
    customer = make_customer("1000.00")
    payment = pay(db, gateway, customer, "100.00")

    assert payment.status == S.COMPLETED
    assert statuses(db, payment) == [
        S.INITIATED,
        S.FUNDS_HELD,
        S.SENT_TO_BILLER,
        S.COMPLETED,
    ]
    assert balances(db, customer) == {
        "available_balance": Decimal("897.50"),
        "held_balance": Decimal(0),
    }


def test_biller_failure_releases_hold(db, make_customer):
    gateway = FakeBillerGateway(outcome="fail")
    customer = make_customer("1000.00")
    payment = pay(db, gateway, customer, "100.00")

    assert payment.status == S.REFUNDED
    assert payment.error_code == "BILLER_REJECTED"
    assert balances(db, customer)["available_balance"] == Decimal("1000.00")
    assert balances(db, customer)["held_balance"] == Decimal(0)


# ------------------------------------------------------ insufficient balance

def test_insufficient_balance_is_rejected(db, gateway, make_customer):
    customer = make_customer("50.00")
    payment = pay(db, gateway, customer, "100.00")

    assert payment.status == S.REJECTED
    assert payment.error_code == "INSUFFICIENT_FUNDS"
    assert gateway.send_calls == 0
    assert balances(db, customer)["available_balance"] == Decimal("50.00")


# -------------------------------------------------------------- idempotency

def test_duplicate_request_returns_same_payment(db, gateway, make_customer):
    customer = make_customer("1000.00")
    first = pay(db, gateway, customer, "100.00", key="key-12345678")
    second = pay(db, gateway, customer, "100.00", key="key-12345678")

    assert first.id == second.id
    assert gateway.send_calls == 1
    assert balances(db, customer)["available_balance"] == Decimal("897.50")


def test_same_key_different_payload_conflicts(db, gateway, make_customer):
    customer = make_customer("1000.00")
    pay(db, gateway, customer, "100.00", key="key-12345678")

    with pytest.raises(IdempotencyConflictError):
        pay(db, gateway, customer, "200.00", key="key-12345678")


# --------------------------------------------------------------- fraud chain

def test_amount_above_max_is_rejected(db, gateway, make_customer):
    customer = make_customer("20000.00")
    payment = pay(db, gateway, customer, "10001.00")

    assert payment.status == S.REJECTED
    assert payment.error_code == "AMOUNT_OUT_OF_RANGE"


def test_basic_tier_daily_limit(db, gateway, make_customer):
    customer = make_customer("20000.00")
    assert pay(db, gateway, customer, "3000.00").status == S.COMPLETED

    second = pay(db, gateway, customer, "3000.00")
    assert second.status == S.REJECTED
    assert second.error_code == "DAILY_LIMIT_EXCEEDED"


def test_velocity_limit(db, gateway, make_customer):
    customer = make_customer("1000.00")

    for _ in range(service.VELOCITY_MAX_PAYMENTS):
        assert pay(db, gateway, customer, "1.00").status == S.COMPLETED

    blocked = pay(db, gateway, customer, "1.00")
    assert blocked.status == S.REJECTED
    assert blocked.error_code == "VELOCITY_LIMIT_EXCEEDED"


# ------------------------------------------------- timeout / unknown / retry

def test_biller_timeout_moves_to_unknown_and_keeps_hold(db, make_customer):
    gateway = FakeBillerGateway(outcome="timeout")
    customer = make_customer("1000.00")
    payment = pay(db, gateway, customer, "100.00")

    assert payment.status == S.UNKNOWN
    assert payment.next_retry_at is not None
    assert balances(db, customer)["held_balance"] == Decimal("102.50")


def test_retry_resolves_unknown_when_biller_processed_it(db, make_customer):
    gateway = FakeBillerGateway(
        outcome="timeout",
        processed_on_timeout=True,
    )
    customer = make_customer("1000.00")
    payment = pay(db, gateway, customer, "100.00")

    [resolved] = service.retry_unknown_payments(
        db,
        gateway_resolver(gateway),
        now=future(),
    )

    assert resolved.id == payment.id
    assert resolved.status == S.COMPLETED
    assert resolved.retry_count == 1
    assert balances(db, customer) == {
        "available_balance": Decimal("897.50"),
        "held_balance": Decimal(0),
    }


def test_retry_resends_when_biller_never_saw_it(db, make_customer):
    gateway = FakeBillerGateway(
        outcome="timeout",
        processed_on_timeout=False,
    )
    customer = make_customer("1000.00")
    payment = pay(db, gateway, customer, "100.00")

    gateway.outcome = "success"

    [resolved] = service.retry_unknown_payments(
        db,
        gateway_resolver(gateway),
        now=future(),
    )

    assert resolved.id == payment.id
    assert resolved.status == S.COMPLETED
    assert gateway.send_calls == 2


def test_retries_are_exhausted_then_left_for_manual_review(
    db,
    make_customer,
):
    gateway = FakeBillerGateway(outcome="pending")
    customer = make_customer("1000.00")
    payment = pay(db, gateway, customer, "100.00")

    assert payment.status == S.UNKNOWN

    base = future()

    for i in range(1, service.MAX_RETRIES + 1):
        service.retry_unknown_payments(
            db,
            gateway_resolver(gateway),
            now=base + timedelta(days=i),
        )

    db.refresh(payment)

    assert payment.status == S.UNKNOWN
    assert payment.retry_count == service.MAX_RETRIES
    assert payment.next_retry_at is None

    assert service.retry_unknown_payments(
        db,
        gateway_resolver(gateway),
        now=base + timedelta(days=99),
    ) == []

    assert balances(db, customer)["held_balance"] == Decimal("102.50")


def test_retry_does_not_run_before_due_time(db, make_customer):
    gateway = FakeBillerGateway(outcome="timeout")
    customer = make_customer("1000.00")

    payment = pay(db, gateway, customer, "100.00")

    assert payment.status == S.UNKNOWN
    assert payment.next_retry_at is not None

    processed = service.retry_unknown_payments(
        db,
        gateway_resolver(gateway),
        now=datetime.now(UTC),
    )

    assert processed == []
    assert gateway.send_calls == 1
    assert payment.retry_count == 0


# ------------------------------------------------------ reconciliation

class CrashAfterSendGateway(FakeBillerGateway):
    """Simulates an application crash after sending the payment."""

    def send(self, external_reference, subscriber_number, amount):
        raise RuntimeError("Simulated crash after sending to biller")


class ReconciliationGateway(FakeBillerGateway):

    def __init__(self, status):
        super().__init__(outcome="success")
        self.status = status
        self.checked_references = []
        self.sent_references = []

    def get_status(self, external_reference):
        self.checked_references.append(external_reference)

        if isinstance(self.status, Exception):
            raise self.status

        return self.status

    def send(self, external_reference, subscriber_number, amount):
        self.sent_references.append(external_reference)
        return super().send(
            external_reference,
            subscriber_number,
            amount,
        )


def create_stale_sent_payment(db, make_customer):
    customer = make_customer("1000.00")
    crash_gateway = CrashAfterSendGateway()

    with pytest.raises(RuntimeError, match="Simulated crash"):
        pay(db, crash_gateway, customer, "100.00")

    payment = db.scalar(
        select(Payment).where(Payment.customer_id == customer.id)
    )

    assert payment is not None
    assert payment.status == S.SENT_TO_BILLER

    return customer, payment


def test_reconciliation_completes_successful_payment(db, make_customer):
    customer, payment = create_stale_sent_payment(db, make_customer)

    gateway = ReconciliationGateway(
        BillerResult(
            BillerStatus.SUCCESS,
            None,
            "Payment successful",
        )
    )

    [resolved] = service.reconcile_sent_payments(
        db,
        gateway_resolver(gateway),
        now=future(),
    )

    assert resolved.id == payment.id
    assert resolved.status == S.COMPLETED
    assert gateway.checked_references == [payment.external_reference]
    assert balances(db, customer)["held_balance"] == Decimal(0)


def test_reconciliation_marks_failed_payment(db, make_customer):
    customer, payment = create_stale_sent_payment(db, make_customer)

    gateway = ReconciliationGateway(
        BillerResult(
            BillerStatus.FAILED,
            "BILLER_REJECTED",
            "Payment failed",
        )
    )

    [resolved] = service.reconcile_sent_payments(
        db,
        gateway_resolver(gateway),
        now=future(),
    )

    assert resolved.id == payment.id
    assert resolved.status == S.REFUNDED
    assert resolved.error_code == "BILLER_REJECTED"
    assert balances(db, customer)["available_balance"] == Decimal("1000.00")
    assert balances(db, customer)["held_balance"] == Decimal(0)


def test_reconciliation_pending_moves_payment_to_unknown(
    db,
    make_customer,
):
    customer, payment = create_stale_sent_payment(db, make_customer)

    gateway = ReconciliationGateway(
        BillerResult(
            BillerStatus.PENDING,
            None,
            "Still processing",
        )
    )

    [resolved] = service.reconcile_sent_payments(
        db,
        gateway_resolver(gateway),
        now=future(),
    )

    assert resolved.id == payment.id
    assert resolved.status == S.UNKNOWN
    assert resolved.next_retry_at is not None
    assert balances(db, customer)["held_balance"] == Decimal("102.50")


def test_reconciliation_timeout_moves_payment_to_unknown(
    db,
    make_customer,
):
    customer, payment = create_stale_sent_payment(db, make_customer)

    gateway = ReconciliationGateway(
        BillerTimeoutError("Biller status request timed out")
    )

    [resolved] = service.reconcile_sent_payments(
        db,
        gateway_resolver(gateway),
        now=future(),
    )

    assert resolved.id == payment.id
    assert resolved.status == S.UNKNOWN
    assert resolved.next_retry_at is not None
    assert balances(db, customer)["held_balance"] == Decimal("102.50")


def test_reconciliation_resends_when_biller_returns_not_found(
    db,
    make_customer,
):
    customer, payment = create_stale_sent_payment(db, make_customer)

    gateway = ReconciliationGateway(
        BillerResult(
            BillerStatus.NOT_FOUND,
            None,
            "Payment not found",
        )
    )

    [resolved] = service.reconcile_sent_payments(
        db,
        gateway_resolver(gateway),
        now=future(),
    )

    assert resolved.id == payment.id
    assert resolved.status == S.COMPLETED

    # The resend must use the original external reference.
    assert gateway.sent_references == [payment.external_reference]
    assert balances(db, customer)["held_balance"] == Decimal(0)
