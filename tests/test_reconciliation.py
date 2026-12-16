from datetime import UTC, date, datetime
from decimal import Decimal

from sqlalchemy import select

from src.accounts.models import Hold, HoldStatus, LedgerEntry
from src.billers.gateway import FakeBillerGateway
from src.payments import service as payment_service
from src.payments.models import PaymentStatus
from src.payments.schemas import PaymentCreate
from src.reconciliation.models import ReconciliationResult, ReviewStatus
from src.reconciliation.service import process_settlement


def test_failed_payment_listed_is_flagged_without_changing_money(db, make_customer):
    customer = make_customer("1000.00")
    payment = payment_service.initiate_payment(
        db,
        PaymentCreate(
            customer_id=customer.id,
            subscriber_number="01099999999",
            bill_amount=Decimal("350.00"),
        ),
        idempotency_key="reconciliation-hc7-001",
        gateway=FakeBillerGateway(outcome="fail"),
    )
    hold = db.get(Hold, payment.hold_id)
    ledger_before = db.scalars(
        select(LedgerEntry)
        .where(LedgerEntry.wallet_id == payment.wallet_id)
        .order_by(LedgerEntry.id)
    ).all()
    ledger_snapshot = [
        (entry.id, entry.entry_type, entry.amount, entry.hold_id)
        for entry in ledger_before
    ]
    payment_status = payment.status
    hold_status = hold.status

    items = process_settlement(
        db,
        biller="ElectroCo",
        settlement_date=date(2026, 12, 16),
        cutoff=datetime(2026, 12, 16, 23, 59, 59, tzinfo=UTC),
        is_complete=True,
        rows=[
            {
                "external_reference": payment.external_reference,
                "amount": "350.00",
                "transaction_date": datetime(2026, 12, 16, 12, tzinfo=UTC),
            }
        ],
    )

    db.refresh(payment)
    db.refresh(hold)
    ledger_after = db.scalars(
        select(LedgerEntry)
        .where(LedgerEntry.wallet_id == payment.wallet_id)
        .order_by(LedgerEntry.id)
    ).all()

    assert payment_status == PaymentStatus.REFUNDED
    assert payment.status == payment_status
    assert hold.status == hold_status == HoldStatus.RELEASED
    assert [
        (entry.id, entry.entry_type, entry.amount, entry.hold_id)
        for entry in ledger_after
    ] == ledger_snapshot
    assert len(items) == 1
    assert items[0].result == ReconciliationResult.MATCHED
    assert items[0].review_status == ReviewStatus.OPEN
    assert "refunded" in items[0].discrepancy_reason.lower()
