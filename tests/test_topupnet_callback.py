
from decimal import Decimal

from src.accounts import service as accounts_service
from src.billers.gateway import FakeBillerGateway
from src.fees import FeeCalculator
from src.payments import service
from src.payments.models import PaymentStatus as S
from src.payments.schemas import PaymentCreate


def create_pending_payment(db, customer):
    gateway = FakeBillerGateway(outcome="pending")

    payment = service.initiate_payment(
        db,
        PaymentCreate(
            customer_id=customer.id,
            biller="TopUpNet",
            subscriber_number="01099999999",
            bill_amount=Decimal("100.00"),
        ),
        idempotency_key="topupnet-test-key",
        gateways=lambda biller: gateway,
        calculator=FeeCalculator(),
    )

    return payment


def test_topupnet_success_callback(db, make_customer):
    customer = make_customer("1000.00")
    payment = create_pending_payment(db, customer)

    assert payment.status == S.UNKNOWN

    resolved = service.process_topupnet_callback(
        db,
        payment.external_reference,
        "success",
    )

    assert resolved.status == S.COMPLETED
    assert resolved.next_retry_at is None

    assert accounts_service.get_wallet_balance(db, customer.id) == {
        "available_balance": Decimal("898.50"),
        "held_balance": Decimal(0),
    }


def test_topupnet_failed_callback_releases_hold(db, make_customer):
    customer = make_customer("1000.00")
    payment = create_pending_payment(db, customer)

    resolved = service.process_topupnet_callback(
        db,
        payment.external_reference,
        "failed",
    )

    assert resolved.status == S.REFUNDED
    assert resolved.error_code == "TOPUPNET_FAILED"

    assert accounts_service.get_wallet_balance(db, customer.id) == {
        "available_balance": Decimal("1000.00"),
        "held_balance": Decimal(0),
    }


def test_duplicate_topupnet_callback_does_not_charge_twice(
    db,
    make_customer,
):
    customer = make_customer("1000.00")
    payment = create_pending_payment(db, customer)

    service.process_topupnet_callback(
        db,
        payment.external_reference,
        "success",
    )

    service.process_topupnet_callback(
        db,
        payment.external_reference,
        "success",
    )

    assert payment.status == S.COMPLETED

    assert accounts_service.get_wallet_balance(db, customer.id) == {
        "available_balance": Decimal("898.50"),
        "held_balance": Decimal(0),
    }


def test_topupnet_callback_unknown_reference(db):
    import pytest

    from src.payments.exceptions import PaymentNotFoundError

    with pytest.raises(PaymentNotFoundError):
        service.process_topupnet_callback(
            db,
            "unknown-reference",
            "success",
        )
