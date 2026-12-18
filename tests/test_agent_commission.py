
from decimal import Decimal

from sqlalchemy import select

from src.accounts.models import Agent, AgentLedgerEntry, AgentWallet
from src.billers.gateway import FakeBillerGateway
from src.fees import FeeCalculator
from src.payments import service
from src.payments.models import PaymentStatus
from src.payments.schemas import PaymentCreate


def create_agent(db):
    agent = Agent(
        full_name="Commission Test Agent",
        is_active=True,
    )
    db.add(agent)
    db.flush()
    return agent


def create_agent_payment(
    db,
    customer,
    agent,
    gateway,
    biller="ElectroCo",
):
    data = PaymentCreate(
        customer_id=customer.id,
        agent_id=agent.id,
        biller=biller,
        subscriber_number="01099999999",
        bill_amount=Decimal("100.00"),
    )

    return service.initiate_payment(
        db=db,
        data=data,
        idempotency_key="agent-commission-test-key",
        gateways=lambda name: gateway,
        calculator=FeeCalculator(),
    )


def test_successful_payment_credits_agent_commission(
    db,
    make_customer,
    gateway,
):
    customer = make_customer("1000.00")
    agent = create_agent(db)

    payment = create_agent_payment(
        db,
        customer,
        agent,
        gateway,
    )

    assert payment.status == PaymentStatus.COMPLETED
    assert payment.fee_amount == Decimal("2.50")
    assert payment.commission_amount == Decimal("1.00")

    wallet = db.scalar(
        select(AgentWallet).where(
            AgentWallet.agent_id == agent.id
        )
    )

    assert wallet is not None

    entries = db.scalars(
        select(AgentLedgerEntry).where(
            AgentLedgerEntry.agent_wallet_id == wallet.id
        )
    ).all()

    assert len(entries) == 1
    assert entries[0].payment_id == payment.id
    assert entries[0].amount == Decimal("1.00")


def test_failed_payment_does_not_credit_agent_commission(
    db,
    make_customer,
):
    customer = make_customer("1000.00")
    agent = create_agent(db)
    gateway = FakeBillerGateway(outcome="fail")

    payment = create_agent_payment(
        db,
        customer,
        agent,
        gateway,
    )

    assert payment.status == PaymentStatus.REFUNDED

    wallet = db.scalar(
        select(AgentWallet).where(
            AgentWallet.agent_id == agent.id
        )
    )

    assert wallet is None

    entries = db.scalars(
        select(AgentLedgerEntry)
    ).all()

    assert entries == []


def test_duplicate_topupnet_callback_does_not_duplicate_commission(
    db,
    make_customer,
):
    customer = make_customer("1000.00")
    agent = create_agent(db)

    gateway = FakeBillerGateway(
        outcome="timeout",
        processed_on_timeout=False,
    )

    payment = create_agent_payment(
        db,
        customer,
        agent,
        gateway,
        biller="TopUpNet",
    )

    assert payment.status == PaymentStatus.UNKNOWN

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

    db.refresh(payment)

    assert payment.status == PaymentStatus.COMPLETED

    entries = db.scalars(
        select(AgentLedgerEntry).where(
            AgentLedgerEntry.payment_id == payment.id
        )
    ).all()

    assert len(entries) == 1
    assert entries[0].amount == Decimal("0.60")
