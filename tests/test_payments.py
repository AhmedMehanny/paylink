"""Payment service tests.

Documentation of what is covered
================================

Payment state machine (src/payments/models.py)
----------------------------------------------
    Initiated    -> FundsHeld, Rejected
    FundsHeld    -> SentToBiller, Failed
    SentToBiller -> Completed, Failed, Unknown
    Unknown      -> Completed, Failed, SentToBiller (resend when the biller
                    never saw the payment)
    Completed    -> Refunded
    Failed       -> Refunded
    Rejected, Refunded are final.

A failed biller payment always passes through Failed and then Refunded in
the same transaction, so the hold is released and the wallet is whole again.

Timeouts
--------
* SentToBiller timeout: a payment still SentToBiller after
  SENT_TO_BILLER_TIMEOUT_SECONDS (120 s) is picked up by reconciliation.
  It is asked for its status at the biller and settled, resent (biller says
  not found) or moved to Unknown (pending or biller timeout).
* Biller timeout during send: the payment becomes Unknown and the hold stays.

Unknown state
-------------
* The hold stays active while the outcome is uncertain.
* Retries run 3 times, after 1, 5 and 15 minutes (RETRY_DELAYS_SECONDS).
  After the last one next_retry_at is None and the payment stays Unknown
  for manual review / settlement reconciliation.
* An Unknown payment can be resolved by a retry, a TopUpNet callback, or
  the settlement helpers resolve_unknown_as_completed / _as_failed. These
  helpers tolerate replays.

Concurrency and idempotency (NFR1)
----------------------------------
The same Idempotency-Key sent 50 times, one after another or at the same
time, must create one payment, one biller call and one hold. The concurrent
tests need a real multi-connection database (PostgreSQL) and are skipped
otherwise.
"""
import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from itertools import product

import pytest
from sqlalchemy import func, select
from sqlalchemy.orm import sessionmaker

from src.accounts import service as accounts_service
from src.billers.gateway import (
    BillerResult,
    BillerStatus,
    BillerTimeoutError,
    FakeBillerGateway,
)
from src.fees import FeeCalculator
from src.payments import service
from src.payments.exceptions import (
    IdempotencyConflictError,
    InvalidPaymentTransitionError,
    PaymentNotFoundError,
)
from src.payments.models import Payment
from src.payments.models import PaymentStatus as S
from src.payments.models import apply_transition, get_state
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


# ------------------------------------------------------------ test doubles

class CrashAfterSendGateway(FakeBillerGateway):
    """Simulates an application crash after sending the payment."""

    def send(self, external_reference, subscriber_number, amount):
        raise RuntimeError("Simulated crash after sending to biller")


class ReconciliationGateway(FakeBillerGateway):
    """Answers get_status with a fixed result (or raises it if exception)."""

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


def make_unknown_payment(db, make_customer, biller="ElectroCo"):
    """A payment left Unknown by a biller timeout, hold still active."""
    customer = make_customer("1000.00")
    payment = pay(
        db,
        FakeBillerGateway(outcome="timeout"),
        customer,
        "100.00",
        biller=biller,
    )
    assert payment.status == S.UNKNOWN
    return customer, payment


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
    assert statuses(db, payment) == [
        S.INITIATED,
        S.FUNDS_HELD,
        S.SENT_TO_BILLER,
        S.FAILED,
        S.REFUNDED,
    ]
    assert balances(db, customer)["available_balance"] == Decimal("1000.00")
    assert balances(db, customer)["held_balance"] == Decimal(0)


# ------------------------------------------------------ insufficient balance

def test_insufficient_balance_is_rejected(db, gateway, make_customer):
    customer = make_customer("50.00")
    payment = pay(db, gateway, customer, "100.00")

    assert payment.status == S.REJECTED
    assert payment.error_code == "INSUFFICIENT_FUNDS"
    assert statuses(db, payment) == [S.INITIATED, S.REJECTED]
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


def test_amount_below_min_is_rejected(db, gateway, make_customer):
    customer = make_customer("1000.00")

    low = pay(db, gateway, customer, "4.99")
    assert low.status == S.REJECTED
    assert low.error_code == "AMOUNT_OUT_OF_RANGE"

    assert pay(db, gateway, customer, "5.00").status == S.COMPLETED


def test_basic_tier_daily_limit(db, gateway, make_customer):
    customer = make_customer("20000.00")
    assert pay(db, gateway, customer, "3000.00").status == S.COMPLETED

    second = pay(db, gateway, customer, "3000.00")
    assert second.status == S.REJECTED
    assert second.error_code == "DAILY_LIMIT_EXCEEDED"


def test_velocity_limit(db, gateway, make_customer):
    customer = make_customer("1000.00")

    for _ in range(service.VELOCITY_MAX_PAYMENTS):
        assert pay(db, gateway, customer, "5.00").status == S.COMPLETED

    blocked = pay(db, gateway, customer, "5.00")
    assert blocked.status == S.REJECTED
    assert blocked.error_code == "VELOCITY_LIMIT_EXCEEDED"


# ------------------------------------------------- state machine (item 7)

_ALLOWED = {
    S.INITIATED: {S.FUNDS_HELD, S.REJECTED},
    S.FUNDS_HELD: {S.SENT_TO_BILLER, S.FAILED},
    S.SENT_TO_BILLER: {S.COMPLETED, S.FAILED, S.UNKNOWN},
    S.UNKNOWN: {S.COMPLETED, S.FAILED, S.SENT_TO_BILLER},
    S.COMPLETED: {S.REFUNDED},
    S.FAILED: {S.REFUNDED},
    S.REJECTED: set(),
    S.REFUNDED: set(),
}

_TRANSITIONS = [
    pytest.param(a, b, id=f"{a.value}->{b.value}")
    for a, b in product(list(S), list(S))
]


@pytest.mark.parametrize(("current", "target"), _TRANSITIONS)
def test_state_machine_transitions(current, target):
    """Every pair of statuses: allowed ones apply, all others are refused."""
    payment = Payment(status=current)

    if target in _ALLOWED[current]:
        previous = apply_transition(payment, target)

        assert previous == current
        assert payment.status == target

        if target in {S.COMPLETED, S.FAILED, S.REJECTED}:
            assert payment.completed_at is not None
    else:
        with pytest.raises(InvalidPaymentTransitionError):
            apply_transition(payment, target)

        assert payment.status == current
        assert payment.completed_at is None


def test_final_states():
    assert {s for s in S if get_state(s).is_final} == {
        S.REJECTED,
        S.REFUNDED,
    }
    assert all(get_state(s).status == s for s in S)


# ------------------------------------------------- timeout / unknown / retry

def test_biller_timeout_moves_to_unknown_and_keeps_hold(db, make_customer):
    gateway = FakeBillerGateway(outcome="timeout")
    customer = make_customer("1000.00")
    payment = pay(db, gateway, customer, "100.00")

    assert payment.status == S.UNKNOWN
    assert payment.next_retry_at is not None
    assert statuses(db, payment) == [
        S.INITIATED,
        S.FUNDS_HELD,
        S.SENT_TO_BILLER,
        S.UNKNOWN,
    ]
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


def test_retry_fails_and_refunds_when_biller_reports_failure(
    db,
    make_customer,
):
    customer, payment = make_unknown_payment(db, make_customer)

    gateway = ReconciliationGateway(
        BillerResult(BillerStatus.FAILED, "BILLER_REJECTED", "Rejected")
    )

    [resolved] = service.retry_unknown_payments(
        db,
        gateway_resolver(gateway),
        now=future(),
    )

    assert resolved.id == payment.id
    assert resolved.status == S.REFUNDED
    assert resolved.next_retry_at is None
    assert balances(db, customer) == {
        "available_balance": Decimal("1000.00"),
        "held_balance": Decimal(0),
    }


def test_retry_timeout_keeps_payment_unknown_and_reschedules(
    db,
    make_customer,
):
    customer, payment = make_unknown_payment(db, make_customer)

    gateway = ReconciliationGateway(BillerTimeoutError("status timed out"))

    [resolved] = service.retry_unknown_payments(
        db,
        gateway_resolver(gateway),
        now=future(),
    )

    assert resolved.status == S.UNKNOWN
    assert resolved.retry_count == 1
    assert resolved.next_retry_at is not None
    assert balances(db, customer)["held_balance"] == Decimal("102.50")


def test_retry_schedule_is_1_5_15_minutes(db, make_customer):
    gateway = FakeBillerGateway(outcome="pending")
    customer = make_customer("1000.00")

    before = datetime.now(UTC)
    payment = pay(db, gateway, customer, "100.00")
    after = datetime.now(UTC)

    assert payment.status == S.UNKNOWN

    first_due = service._to_utc(payment.next_retry_at)
    assert (
        before + timedelta(minutes=1)
        <= first_due
        <= after + timedelta(minutes=1)
    )

    # One second early: nothing is due yet.
    assert service.retry_unknown_payments(
        db,
        gateway_resolver(gateway),
        now=first_due - timedelta(seconds=1),
    ) == []

    now = first_due
    for delay in (timedelta(minutes=5), timedelta(minutes=15)):
        [attempt] = service.retry_unknown_payments(
            db,
            gateway_resolver(gateway),
            now=now,
        )
        assert service._to_utc(attempt.next_retry_at) == now + delay
        now = service._to_utc(attempt.next_retry_at)

    [last] = service.retry_unknown_payments(
        db,
        gateway_resolver(gateway),
        now=now,
    )

    assert last.retry_count == 3
    assert last.status == S.UNKNOWN
    assert last.next_retry_at is None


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


# ---------------------------------------- resolving Unknown payments (item 7)

def test_resolve_unknown_as_completed_and_replay(db, make_customer):
    customer, payment = make_unknown_payment(db, make_customer)

    resolved = service.resolve_unknown_as_completed(db, payment.id)

    assert resolved.status == S.COMPLETED
    assert balances(db, customer) == {
        "available_balance": Decimal("897.50"),
        "held_balance": Decimal(0),
    }

    events_before = len(service.get_payment_events(db, payment.id))
    again = service.resolve_unknown_as_completed(db, payment.id)

    assert again.status == S.COMPLETED
    assert len(service.get_payment_events(db, payment.id)) == events_before


def test_resolve_unknown_as_failed_and_replay(db, make_customer):
    customer, payment = make_unknown_payment(db, make_customer)

    resolved = service.resolve_unknown_as_failed(db, payment.id)

    assert resolved.status == S.REFUNDED
    assert resolved.error_code == "SETTLEMENT_MISSING"
    assert balances(db, customer) == {
        "available_balance": Decimal("1000.00"),
        "held_balance": Decimal(0),
    }

    events_before = len(service.get_payment_events(db, payment.id))
    again = service.resolve_unknown_as_failed(db, payment.id)

    assert again.status == S.REFUNDED
    assert len(service.get_payment_events(db, payment.id)) == events_before


def test_only_unknown_payments_can_be_resolved(db, gateway, make_customer):
    customer = make_customer("1000.00")
    completed = pay(db, gateway, customer, "100.00")
    assert completed.status == S.COMPLETED

    with pytest.raises(InvalidPaymentTransitionError):
        service.resolve_unknown_as_failed(db, completed.id)

    # A refunded payment cannot be turned into a completed one.
    _, refunded = make_unknown_payment(db, make_customer)
    service.resolve_unknown_as_failed(db, refunded.id)

    with pytest.raises(InvalidPaymentTransitionError):
        service.resolve_unknown_as_completed(db, refunded.id)


def test_resolve_unknown_missing_payment(db):
    with pytest.raises(PaymentNotFoundError):
        service.resolve_unknown_as_completed(db, 999_999)

    with pytest.raises(PaymentNotFoundError):
        service.resolve_unknown_as_failed(db, 999_999)


# ----------------------------------------------- TopUpNet callback (item 7)

def test_topupnet_callback_success_resolves_unknown(db, make_customer):
    customer, payment = make_unknown_payment(
        db, make_customer, biller="TopUpNet"
    )

    resolved = service.process_topupnet_callback(
        db, payment.external_reference, "success"
    )

    assert resolved.status == S.COMPLETED
    assert resolved.next_retry_at is None
    assert balances(db, customer)["held_balance"] == Decimal(0)


def test_topupnet_callback_failed_refunds_unknown(db, make_customer):
    customer, payment = make_unknown_payment(
        db, make_customer, biller="TopUpNet"
    )

    resolved = service.process_topupnet_callback(
        db, payment.external_reference, "failed"
    )

    assert resolved.status == S.REFUNDED
    assert resolved.error_code == "TOPUPNET_FAILED"
    assert balances(db, customer) == {
        "available_balance": Decimal("1000.00"),
        "held_balance": Decimal(0),
    }


def test_topupnet_duplicate_callback_is_ignored(db, make_customer):
    _, payment = make_unknown_payment(db, make_customer, biller="TopUpNet")

    service.process_topupnet_callback(
        db, payment.external_reference, "success"
    )
    events_before = len(service.get_payment_events(db, payment.id))

    again = service.process_topupnet_callback(
        db, payment.external_reference, "failed"
    )

    assert again.status == S.COMPLETED
    assert len(service.get_payment_events(db, payment.id)) == events_before


def test_topupnet_callback_rejects_unknown_reference_and_other_billers(
    db,
    make_customer,
):
    with pytest.raises(PaymentNotFoundError):
        service.process_topupnet_callback(db, "does-not-exist", "success")

    _, other = make_unknown_payment(db, make_customer, biller="ElectroCo")

    with pytest.raises(PaymentNotFoundError):
        service.process_topupnet_callback(
            db, other.external_reference, "success"
        )


# ------------------------------------------------- reconciliation / timeout

def test_reconcile_waits_for_sent_to_biller_timeout(db, make_customer):
    _, payment = create_stale_sent_payment(db, make_customer)

    sent_at = service._to_utc(
        service.get_payment_events(db, payment.id)[-1].created_at
    )
    timeout = timedelta(seconds=service.SENT_TO_BILLER_TIMEOUT_SECONDS)

    gateway = ReconciliationGateway(
        BillerResult(BillerStatus.PENDING, None, "Still processing")
    )

    # One second before the timeout: left alone, biller not even asked.
    assert service.reconcile_sent_payments(
        db,
        gateway_resolver(gateway),
        now=sent_at + timeout - timedelta(seconds=1),
    ) == []
    assert gateway.checked_references == []

    db.refresh(payment)
    assert payment.status == S.SENT_TO_BILLER

    # Exactly at the timeout it is reconciled.
    [resolved] = service.reconcile_sent_payments(
        db,
        gateway_resolver(gateway),
        now=sent_at + timeout,
    )

    assert resolved.id == payment.id
    assert resolved.status == S.UNKNOWN


def test_reconcile_ignores_payments_that_are_not_sent(
    db,
    gateway,
    make_customer,
):
    customer = make_customer("1000.00")
    assert pay(db, gateway, customer, "100.00").status == S.COMPLETED

    spy = ReconciliationGateway(
        BillerResult(BillerStatus.SUCCESS, None, "ok")
    )

    assert service.reconcile_sent_payments(
        db,
        gateway_resolver(spy),
        now=future(),
    ) == []
    assert spy.checked_references == []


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


# ------------------------------------- idempotency repeated 50 times (NFR1)

REPEATS = 50


def test_same_idempotency_key_repeated_50_times(db, gateway, make_customer):
    """NFR1: 50 identical requests give one payment, one send, one hold."""
    customer = make_customer("1000.00")
    key = f"nfr1-{uuid.uuid4().hex}"

    ids = {
        pay(db, gateway, customer, "100.00", key=key).id
        for _ in range(REPEATS)
    }

    assert len(ids) == 1
    assert gateway.send_calls == 1
    assert balances(db, customer) == {
        "available_balance": Decimal("897.50"),
        "held_balance": Decimal(0),
    }

    count = db.scalar(
        select(func.count(Payment.id)).where(
            Payment.customer_id == customer.id
        )
    )
    assert count == 1


def test_same_key_50_times_with_different_payload_always_conflicts(
    db,
    gateway,
    make_customer,
):
    customer = make_customer("1000.00")
    key = f"nfr1-{uuid.uuid4().hex}"
    pay(db, gateway, customer, "100.00", key=key)

    for _ in range(REPEATS):
        with pytest.raises(IdempotencyConflictError):
            pay(db, gateway, customer, "200.00", key=key)

    assert gateway.send_calls == 1


# ---------------------------------------- concurrency, full payment (item 6)

def _session_factory(db):
    """New sessions on their own connections, PostgreSQL only.

    Threads cannot share one session, and row locks (with_for_update) only
    exist on a real multi-connection database.
    """
    engine = db.get_bind().engine

    if engine.dialect.name != "postgresql":
        pytest.skip("Concurrency tests need PostgreSQL")

    # Make the customer and wallet visible to the other connections.
    db.commit()

    return sessionmaker(bind=engine, expire_on_commit=False)


def _pay_in_own_session(factory, gateway, customer_id, amount, key):
    session = factory()

    try:
        payment = service.initiate_payment(
            session,
            PaymentCreate(
                customer_id=customer_id,
                biller="ElectroCo",
                subscriber_number="01099999999",
                bill_amount=Decimal(amount),
            ),
            key,
            gateway_resolver(gateway),
            FeeCalculator(),
        )
        return payment.id
    finally:
        session.close()


def test_concurrent_same_key_creates_one_payment(db, gateway, make_customer):
    """50 simultaneous requests with one key: one payment, one biller call."""
    customer = make_customer("1000.00")
    customer_id = customer.id
    factory = _session_factory(db)
    key = f"nfr1-{uuid.uuid4().hex}"

    with ThreadPoolExecutor(max_workers=10) as pool:
        futures = [
            pool.submit(
                _pay_in_own_session,
                factory,
                gateway,
                customer_id,
                "100.00",
                key,
            )
            for _ in range(REPEATS)
        ]
        ids = {f.result() for f in futures}

    assert len(ids) == 1

    db.expire_all()
    payment = service.get_payment(db, next(iter(ids)))

    assert payment.status == S.COMPLETED
    assert gateway.send_calls == 1
    assert balances(db, customer) == {
        "available_balance": Decimal("897.50"),
        "held_balance": Decimal(0),
    }


def test_concurrent_payments_never_overspend_wallet(
    db,
    gateway,
    make_customer,
):
    """4 payments of 102.50 (with fee) against 250.00: exactly 2 succeed."""
    customer = make_customer("250.00")
    customer_id = customer.id
    factory = _session_factory(db)

    with ThreadPoolExecutor(max_workers=4) as pool:
        futures = [
            pool.submit(
                _pay_in_own_session,
                factory,
                gateway,
                customer_id,
                "100.00",
                f"key-{uuid.uuid4().hex}",
            )
            for _ in range(4)
        ]
        ids = [f.result() for f in futures]

    db.expire_all()
    payments = [service.get_payment(db, i) for i in ids]
    completed = [p for p in payments if p.status == S.COMPLETED]
    rejected = [p for p in payments if p.status == S.REJECTED]

    assert len(completed) == 2
    assert len(rejected) == 2
    assert {p.error_code for p in rejected} == {"INSUFFICIENT_FUNDS"}
    assert gateway.send_calls == 2

    balance = balances(db, customer)
    assert balance["held_balance"] == Decimal(0)
    assert balance["available_balance"] == Decimal("45.00")