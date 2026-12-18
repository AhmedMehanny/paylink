import hashlib
import json
import uuid
from abc import ABC, abstractmethod
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from zoneinfo import ZoneInfo

from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from src.accounts import repository as accounts_repository
from src.accounts import service as accounts_service
from src.accounts.exceptions import (
    AgentNotFoundError,
    InsufficientFundsError,
    WalletBlockedError,
    WalletNotFoundError,
)
from src.accounts.models import Wallet, WalletStatus, WalletTier
from src.billers.gateway import (
    BillerGateway,
    BillerResult,
    BillerStatus,
    BillerTimeoutError,
)
from src.fees import FeeCalculator
from src.notifications.service import enqueue_payment_notifications
from src.payments import repository
from src.payments.exceptions import (
    IdempotencyConflictError,
    InvalidPaymentTransitionError,
    PaymentNotFoundError,
    PaymentRejectedError,
)
from src.payments.models import Payment, PaymentStatus, apply_transition
from src.payments.schemas import PaymentCreate

# --------------------------------------------------
# Business rules
# --------------------------------------------------

MIN_PAYMENT = Decimal("5.00")
MAX_PAYMENT = Decimal("10000.00")

DAILY_LIMITS = {
    WalletTier.BASIC: Decimal("5000.00"),
    WalletTier.VERIFIED: Decimal("30000.00"),
}

VELOCITY_MAX_PAYMENTS = 5
VELOCITY_WINDOW_SECONDS = 60

# Retry schedule for Unknown payments: 3 attempts, after 1, 5 and 15 minutes.
RETRY_DELAYS_SECONDS = (60, 300, 900)
MAX_RETRIES = len(RETRY_DELAYS_SECONDS)

# The daily limit resets at midnight Cairo time.
BUSINESS_TZ = ZoneInfo("Africa/Cairo")

SENT_TO_BILLER_TIMEOUT_SECONDS = 120

S = PaymentStatus

GatewayResolver = Callable[[str], BillerGateway]


# --------------------------------------------------
# Fraud checks - Chain of Responsibility
# --------------------------------------------------

@dataclass
class FraudContext:
    db: Session
    wallet: Wallet
    payment_id: int
    amount: Decimal
    bill_amount: Decimal
    now: datetime


class FraudCheck(ABC):

    def __init__(self) -> None:
        self._next: FraudCheck | None = None

    def set_next(self, nxt: "FraudCheck") -> "FraudCheck":
        self._next = nxt
        return nxt

    def handle(self, ctx: FraudContext) -> None:
        self.check(ctx)

        if self._next is not None:
            self._next.handle(ctx)

    @abstractmethod
    def check(self, ctx: FraudContext) -> None:
        ...


class BlockedWalletCheck(FraudCheck):

    def check(self, ctx: FraudContext) -> None:
        if ctx.wallet.status == WalletStatus.BLOCKED:
            raise PaymentRejectedError(
                "WALLET_BLOCKED",
                "Blocked wallet cannot make payments",
            )


class AmountRangeCheck(FraudCheck):

    def check(self, ctx: FraudContext) -> None:
        if not (MIN_PAYMENT <= ctx.bill_amount <= MAX_PAYMENT):
            raise PaymentRejectedError(
                "AMOUNT_OUT_OF_RANGE",
                f"Payment amount must be between {MIN_PAYMENT} and {MAX_PAYMENT}",
            )


class DailyLimitCheck(FraudCheck):

    def check(self, ctx: FraudContext) -> None:
        limit = DAILY_LIMITS[ctx.wallet.tier]

        # Start of the current day in Cairo, converted back to UTC.
        local_now = ctx.now.astimezone(BUSINESS_TZ)
        day_start = local_now.replace(
            hour=0,
            minute=0,
            second=0,
            microsecond=0,
        ).astimezone(UTC)

        spent = repository.sum_spent_since(
            ctx.db,
            ctx.wallet.id,
            day_start,
            ctx.payment_id,
        )

        # The limit counts the bill amount only, fees are excluded.
        if spent + ctx.bill_amount > limit:
            raise PaymentRejectedError(
                "DAILY_LIMIT_EXCEEDED",
                f"Daily spending limit of {limit} exceeded",
            )


class VelocityCheck(FraudCheck):

    def check(self, ctx: FraudContext) -> None:
        since = ctx.now - timedelta(seconds=VELOCITY_WINDOW_SECONDS)

        recent = repository.count_payments_since(
            ctx.db,
            ctx.wallet.id,
            since,
            ctx.payment_id,
        )

        if recent >= VELOCITY_MAX_PAYMENTS:
            raise PaymentRejectedError(
                "VELOCITY_LIMIT_EXCEEDED",
                "Too many payments in a short time, please try again later",
            )


def build_default_chain() -> FraudCheck:
    # Order: blocked wallet, per-operation limit, velocity, daily limit.
    head = BlockedWalletCheck()
    (
        head.set_next(AmountRangeCheck())
        .set_next(VelocityCheck())
        .set_next(DailyLimitCheck())
    )
    return head


# --------------------------------------------------
# Helpers
# --------------------------------------------------

def _fingerprint(data: PaymentCreate) -> str:
    payload = json.dumps(
        {
            "customer_id": data.customer_id,
            "agent_id": data.agent_id,
            "biller": data.biller,
            "subscriber_number": data.subscriber_number,
            "bill_amount": f"{data.bill_amount:.2f}",
        },
        sort_keys=True,
    )

    return hashlib.sha256(payload.encode()).hexdigest()


def _transition(
    db: Session,
    payment: Payment,
    target: PaymentStatus,
    reason: str | None = None,
) -> None:
    previous = apply_transition(payment, target)

    repository.add_event(
        db,
        payment.id,
        previous,
        target,
        reason,
    )


def _replay(db: Session, record, fingerprint: str) -> Payment:
    if record.request_fingerprint != fingerprint:
        raise IdempotencyConflictError(
            "Idempotency-Key was already used with a different request"
        )

    return repository.get_payment(db, record.payment_id)


def _to_utc(value: datetime) -> datetime:
    if value.tzinfo is None:
        return value.replace(tzinfo=UTC)

    return value.astimezone(UTC)


# --------------------------------------------------
# Public API
# --------------------------------------------------

def initiate_payment(
    db: Session,
    data: PaymentCreate,
    idempotency_key: str,
    gateways: GatewayResolver,
    calculator: FeeCalculator,
    fraud_chain: FraudCheck | None = None,
) -> Payment:

    fingerprint = _fingerprint(data)

    existing = repository.get_idempotency_key(
        db,
        data.customer_id,
        idempotency_key,
    )

    if existing is not None:
        return _replay(db, existing, fingerprint)

    customer = accounts_service.get_customer(db, data.customer_id)

    wallet = accounts_repository.get_wallet_by_customer_id(
        db,
        customer.id,
    )

    if wallet is None:
        raise WalletNotFoundError("Wallet not found")

    if wallet.status == WalletStatus.BLOCKED:
        raise WalletBlockedError("Blocked wallet cannot make payments")

    # Validate the agent when the payment is made on their behalf.
    if data.agent_id is not None:
        agent = accounts_repository.get_agent(db, data.agent_id)

        if agent is None or not agent.is_active:
            raise AgentNotFoundError("Agent not found or inactive")

    # Resolve first: a config error must fail before any money is held.
    # Resolve first: a config error must fail before any money is held.
    gateway = gateways(data.biller)
    fee = calculator.calculate(data.biller, data.bill_amount)
    commission = (
        calculator.commission(fee)
        if data.agent_id is not None
        else Decimal("0.00")
    )

    try:
        payment = repository.create_payment(
            db,
            customer_id=customer.id,
            wallet_id=wallet.id,
            agent_id=data.agent_id,
            biller=data.biller,
            subscriber_number=data.subscriber_number,
            bill_amount=data.bill_amount,
            fee_amount=fee,
            commission_amount=commission,
            total_amount=data.bill_amount + fee,
            status=S.INITIATED,
            external_reference=uuid.uuid4().hex,
        )


        repository.create_idempotency_key(
            db,
            customer.id,
            idempotency_key,
            fingerprint,
            payment.id,
        )

        repository.add_event(
            db,
            payment.id,
            None,
            S.INITIATED,
            "Payment initiated",
        )

        db.commit()

    except IntegrityError:
        db.rollback()

        existing = repository.get_idempotency_key(
            db,
            data.customer_id,
            idempotency_key,
        )

        if existing is None:
            raise

        return _replay(db, existing, fingerprint)

    return _process(
        db,
        payment,
        wallet,
        gateway,
        fraud_chain or build_default_chain(),
    )


def get_payment(db: Session, payment_id: int) -> Payment:
    payment = repository.get_payment(db, payment_id)

    if payment is None:
        raise PaymentNotFoundError("Payment not found")

    return payment


def get_payment_events(db: Session, payment_id: int):
    get_payment(db, payment_id)
    return repository.get_events(db, payment_id)


def resolve_unknown_as_completed(db: Session, payment_id: int) -> Payment:
    """Resolve an Unknown payment as completed, safely tolerating a replay."""
    payment = repository.get_payment_for_update(db, payment_id)

    if payment is None:
        raise PaymentNotFoundError("Payment not found")

    if payment.status == S.COMPLETED:
        return payment

    if payment.status != S.UNKNOWN:
        raise InvalidPaymentTransitionError(
            f"Only Unknown payments can be reconciled, got {payment.status.value}"
        )

    return _complete(db, payment)


def resolve_unknown_as_failed(
    db: Session,
    payment_id: int,
    reason: str = "Payment missing from a complete settlement file",
) -> Payment:
    """Fail and refund an Unknown payment, safely tolerating a replay."""
    payment = repository.get_payment_for_update(db, payment_id)

    if payment is None:
        raise PaymentNotFoundError("Payment not found")

    if payment.status == S.REFUNDED:
        events = repository.get_events(db, payment_id)

        if events and events[-1].from_status == S.FAILED:
            return payment

    if payment.status != S.UNKNOWN:
        raise InvalidPaymentTransitionError(
            f"Only Unknown payments can be reconciled, got {payment.status.value}"
        )

    return _fail(db, payment, "SETTLEMENT_MISSING", reason)


# --------------------------------------------------
# Payment orchestration
# --------------------------------------------------

def _process(db, payment, wallet, gateway, chain) -> Payment:

    ctx = FraudContext(
        db=db,
        wallet=wallet,
        payment_id=payment.id,
        amount=payment.total_amount,
        bill_amount=payment.bill_amount,
        now=datetime.now(UTC),
    )

    try:
        chain.handle(ctx)

    except PaymentRejectedError as exc:
        return _reject(db, payment, exc.code, exc.message)

    try:
        hold = accounts_service.create_wallet_hold(
            db,
            payment.customer_id,
            payment.total_amount,
            commit=False,
        )

        payment.hold_id = hold.id

        _transition(db, payment, S.FUNDS_HELD, "Funds reserved")
        db.commit()

    except InsufficientFundsError as exc:
        db.rollback()
        return _reject(db, payment, "INSUFFICIENT_FUNDS", str(exc))

    except WalletBlockedError as exc:
        db.rollback()
        return _reject(db, payment, "WALLET_BLOCKED", str(exc))

    except Exception:
        db.rollback()
        raise

    return _send_to_biller(db, payment, gateway)


def _send_to_biller(db, payment, gateway) -> Payment:

    # Commit before calling the biller.
    _transition(db, payment, S.SENT_TO_BILLER, "Sending to biller")
    db.commit()

    try:
        result = gateway.send(
            payment.external_reference,
            payment.subscriber_number,
            payment.bill_amount,
        )

    except BillerTimeoutError:
        result = None

    return _settle(db, payment.id, result)


def _settle(db, payment_id, result: BillerResult | None, now=None) -> Payment:
    """Apply a result that arrived while the row was unlocked."""
    payment = repository.get_payment_for_update(db, payment_id)

    # A callback (or another worker) already decided it.
    if payment.status not in (S.SENT_TO_BILLER, S.UNKNOWN):
        db.rollback()
        return payment

    if result and result.status in (BillerStatus.SUCCESS, BillerStatus.FAILED):
        payment.next_retry_at = None
        return _apply_biller_result(db, payment, result)

    if payment.status == S.UNKNOWN:
        db.rollback()
        return payment

    return _mark_unknown(db, payment, "Biller outcome unknown", now)


def _apply_biller_result(
    db,
    payment,
    result: BillerResult,
) -> Payment:

    if result.status == BillerStatus.SUCCESS:
        return _complete(db, payment)

    if result.status == BillerStatus.FAILED:
        return _fail(
            db,
            payment,
            result.error_code,
            result.message,
        )

    return _mark_unknown(db, payment, "Biller response pending")


def _complete(db, payment) -> Payment:
    try:
        accounts_service.capture_wallet_hold(
            db,
            payment.hold_id,
            commit=False,
        )

        _transition(
            db,
            payment,
            S.COMPLETED,
            "Biller confirmed payment",
        )

        # Commission is credited only after successful payment completion.
        if payment.agent_id is not None:
            accounts_repository.create_agent_commission_entry(
                db=db,
                agent_id=payment.agent_id,
                payment_id=payment.id,
                amount=payment.commission_amount,
            )

        enqueue_payment_notifications(
            db,
            payment,
            outcome=S.COMPLETED,
        )

        db.commit()
        return payment

    except Exception:
        db.rollback()
        raise


def _fail(db, payment, error_code, message) -> Payment:
    try:
        payment.next_retry_at = None

        accounts_service.release_wallet_hold(
            db,
            payment.hold_id,
            commit=False,
        )

        payment.error_code = error_code
        payment.failure_reason = message

        _transition(
            db,
            payment,
            S.FAILED,
            message or "Biller rejected payment",
        )

        _transition(
            db,
            payment,
            S.REFUNDED,
            "Held funds released to wallet",
        )

        enqueue_payment_notifications(
            db,
            payment,
            outcome=S.FAILED,
        )

        db.commit()
        return payment

    except Exception:
        db.rollback()
        raise


# --------------------------------------------------
# TopUpNet asynchronous callback
# --------------------------------------------------

def process_topupnet_callback(
    db: Session,
    external_reference: str,
    status: str,
) -> Payment:

    payment = repository.get_payment_by_external_reference(
        db,
        external_reference,
    )

    if payment is None or payment.biller != "TopUpNet":
        raise PaymentNotFoundError("Payment not found")

    # Ignore duplicate callbacks after a final state.
    if payment.status in (
        S.COMPLETED,
        S.FAILED,
        S.REJECTED,
        S.REFUNDED,
    ):
        return payment

    # A callback is only valid after sending the payment to the biller.
    if payment.status not in (S.SENT_TO_BILLER, S.UNKNOWN):
        return payment

    # Stop scheduled retries because the callback resolved the payment.
    payment.next_retry_at = None

    if status == "success":
        return _complete(db, payment)

    if status == "failed":
        return _fail(
            db,
            payment,
            "TOPUPNET_FAILED",
            "TopUpNet reported that the top-up failed",
        )

    return payment


def _reject(db, payment, code: str, message: str) -> Payment:

    payment.error_code = code
    payment.failure_reason = message

    _transition(db, payment, S.REJECTED, message)

    db.commit()
    return payment


def _mark_unknown(db, payment, reason: str, now=None) -> Payment:

    # Hold stays active because the biller outcome is uncertain.
    _transition(db, payment, S.UNKNOWN, reason)

    enqueue_payment_notifications(
        db,
        payment,
        outcome=S.UNKNOWN,
    )

    _schedule_next_retry(
        payment,
        now or datetime.now(UTC),
    )

    db.commit()
    return payment


# --------------------------------------------------
# Retry mechanism
# --------------------------------------------------

def _schedule_next_retry(payment: Payment, now: datetime) -> None:

    if payment.retry_count >= len(RETRY_DELAYS_SECONDS):
        payment.next_retry_at = None
        return

    delay = RETRY_DELAYS_SECONDS[payment.retry_count]

    payment.next_retry_at = now + timedelta(seconds=delay)


def _retry_one(db, payment, gateway, now) -> Payment:

    payment.retry_count += 1
    resent = False

    try:
        result = gateway.get_status(payment.external_reference)

        if result.status == BillerStatus.NOT_FOUND:

            _transition(
                db,
                payment,
                S.SENT_TO_BILLER,
                "Not found at biller, resending",
            )

            db.commit()
            resent = True

            result = gateway.send(
                payment.external_reference,
                payment.subscriber_number,
                payment.bill_amount,
            )

    except BillerTimeoutError:
        result = None

    if resent:
        return _settle(db, payment.id, result, now)

    if result is None or result.status == BillerStatus.PENDING:
        _schedule_next_retry(payment, now)
        db.commit()
        return payment

    return _apply_biller_result(db, payment, result)


def retry_unknown_payments(
    db: Session,
    gateways: GatewayResolver,
    now: datetime | None = None,
) -> list[Payment]:

    now = _to_utc(now or datetime.now(UTC))

    processed = []

    due_payments = repository.get_due_unknown_payments(db, now)

    for due in due_payments:

        payment = repository.get_payment_for_update(db, due.id)

        if (
            payment is None
            or payment.status != S.UNKNOWN
            or payment.next_retry_at is None
            or _to_utc(payment.next_retry_at) > now
        ):
            db.rollback()
            continue

        processed.append(
            _retry_one(db, payment, gateways(payment.biller), now)
        )

    return processed


# --------------------------------------------------
# Reconciliation
# --------------------------------------------------

def reconcile_sent_payments(
    db: Session,
    gateways: GatewayResolver,
    now: datetime | None = None,
) -> list[Payment]:

    now = _to_utc(now or datetime.now(UTC))

    cutoff = now - timedelta(
        seconds=SENT_TO_BILLER_TIMEOUT_SECONDS
    )

    processed = []

    candidates = repository.get_stale_sent_payments(
        db,
        cutoff,
    )

    for candidate in candidates:

        payment = repository.get_payment_for_update(
            db,
            candidate.id,
        )

        if payment is None or payment.status != S.SENT_TO_BILLER:
            db.rollback()
            continue

        events = repository.get_events(db, payment.id)

        if not events:
            db.rollback()
            continue

        latest_event = events[-1]

        if (
            latest_event.to_status != S.SENT_TO_BILLER
            or _to_utc(latest_event.created_at) > cutoff
        ):
            db.rollback()
            continue

        gateway = gateways(payment.biller)

        try:
            result = gateway.get_status(payment.external_reference)

            if result.status == BillerStatus.NOT_FOUND:

                result = gateway.send(
                    payment.external_reference,
                    payment.subscriber_number,
                    payment.bill_amount,
                )

        except BillerTimeoutError:
            result = None

        if result is None or result.status == BillerStatus.PENDING:

            _transition(
                db,
                payment,
                S.UNKNOWN,
                "Reconciliation could not confirm biller result",
            )

            _schedule_next_retry(payment, now)

            enqueue_payment_notifications(
                db,
                payment,
                outcome=S.UNKNOWN,
            )

            db.commit()

        else:
            _apply_biller_result(db, payment, result)

        processed.append(payment)

    return processed