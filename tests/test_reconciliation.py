
from datetime import UTC, datetime, timedelta
from decimal import Decimal

import pytest
from alembic.config import Config
from alembic.script import ScriptDirectory
from sqlalchemy import select

from src.accounts.models import Hold, HoldStatus, LedgerEntry, LedgerEntryType
from src.audit.models import AuditLog
from src.billers.gateway import FakeBillerGateway
from src.fees import FeeCalculator
from src.payments import service as payment_service
from src.payments.models import PaymentStatus
from src.payments.schemas import PaymentCreate
from src.reconciliation.exceptions import (
    InvalidSettlementError,
    SettlementAlreadyExistsError,
)
from src.reconciliation.models import (
    ReconciliationItem,
    ReconciliationResult,
    ReviewStatus,
    SettlementFile,
    SettlementRecord,
)
from src.reconciliation.service import parse_settlement_csv, process_settlement


def _create_unknown_payment(db, make_customer, key, biller="ElectroCo"):
    customer = make_customer("1000.00")
    gateway = FakeBillerGateway(
        outcome="timeout", processed_on_timeout=False
    )

    payment = payment_service.initiate_payment(
        db,
        PaymentCreate(
            customer_id=customer.id,
            biller=biller,
            subscriber_number="01099999999",
            bill_amount=Decimal("350.00"),
        ),
        idempotency_key=key,
        gateways=lambda selected_biller: gateway,
        calculator=FeeCalculator(),
    )
    return payment


def _create_completed_payment(db, make_customer, key):
    customer = make_customer("1000.00")
    gateway = FakeBillerGateway()

    return payment_service.initiate_payment(
        db,
        PaymentCreate(
            customer_id=customer.id,
            biller="ElectroCo",
            subscriber_number="01099999999",
            bill_amount=Decimal("350.00"),
        ),
        idempotency_key=key,
        gateways=lambda biller: gateway,
        calculator=FeeCalculator(),
    )


@pytest.mark.parametrize("file_amount", ("350.00", "425.00"))
def test_failed_payment_listed_is_flagged_without_changing_money(
    db, make_customer, file_amount
):
    customer = make_customer("1000.00")
    gateway = FakeBillerGateway(outcome="fail")

    payment = payment_service.initiate_payment(
        db,
        PaymentCreate(
            customer_id=customer.id,
            biller="ElectroCo",
            subscriber_number="01099999999",
            bill_amount=Decimal("350.00"),
        ),
        idempotency_key="reconciliation-hc7-001",
        gateways=lambda biller: gateway,
        calculator=FeeCalculator(),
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
    settlement_time = datetime.now(UTC)

    items = process_settlement(
        db,
        biller="ElectroCo",
        settlement_date=settlement_time.date(),
        cutoff=settlement_time + timedelta(days=1),
        is_complete=True,
        rows=[
            {
                "external_reference": payment.external_reference,
                "amount": file_amount,
                "transaction_date": settlement_time,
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
    assert items[0].result == ReconciliationResult.STATUS_MISMATCH
    assert items[0].review_status == ReviewStatus.OPEN
    assert "refunded" in items[0].discrepancy_reason.lower()
    assert "350.00" in items[0].discrepancy_reason
    assert file_amount in items[0].discrepancy_reason


def test_unknown_payment_listed_is_completed_and_hold_captured_once(
    db, make_customer
):
    payment = _create_unknown_payment(
        db, make_customer, "reconciliation-unknown-listed-001"
    )
    assert payment.status == PaymentStatus.UNKNOWN
    hold = db.get(Hold, payment.hold_id)
    assert hold.status == HoldStatus.ACTIVE
    now = datetime.now(UTC)

    items = process_settlement(
        db,
        biller="ElectroCo",
        settlement_date=now.date(),
        cutoff=now + timedelta(days=1),
        is_complete=True,
        rows=[
            {
                "external_reference": payment.external_reference,
                "amount": "350.00",
                "transaction_date": now,
            }
        ],
    )

    db.refresh(payment)
    db.refresh(hold)
    debit_entries = db.scalars(
        select(LedgerEntry).where(
            LedgerEntry.wallet_id == payment.wallet_id,
            LedgerEntry.hold_id == hold.id,
        )
    ).all()

    assert payment.status == PaymentStatus.COMPLETED
    assert hold.status == HoldStatus.CAPTURED
    assert len(debit_entries) == 1
    assert items[0].result == ReconciliationResult.AUTO_COMPLETED


def test_unknown_missing_from_complete_file_is_failed_then_refunded(
    db, make_customer
):
    payment = _create_unknown_payment(
        db, make_customer, "reconciliation-unknown-missing-001"
    )
    hold = db.get(Hold, payment.hold_id)
    cutoff = datetime.now(UTC) + timedelta(days=1)

    items = process_settlement(
        db,
        biller="ElectroCo",
        settlement_date=cutoff.date(),
        cutoff=cutoff,
        is_complete=True,
        rows=[],
    )

    db.refresh(payment)
    db.refresh(hold)
    release_entries = db.scalars(
        select(LedgerEntry).where(
            LedgerEntry.wallet_id == payment.wallet_id,
            LedgerEntry.hold_id == hold.id,
        )
    ).all()
    statuses = [event.to_status for event in payment.events]

    assert payment.status == PaymentStatus.REFUNDED
    assert hold.status == HoldStatus.RELEASED
    assert len(release_entries) == 1
    assert PaymentStatus.FAILED in statuses
    assert statuses[-2:] == [PaymentStatus.FAILED, PaymentStatus.REFUNDED]
    assert len(items) == 1
    assert items[0].result == ReconciliationResult.AUTO_FAILED


def test_incomplete_file_and_after_cutoff_payment_do_not_change_unknown(
    db, make_customer
):
    before_cutoff_payment = _create_unknown_payment(
        db,
        make_customer,
        "reconciliation-incomplete-001",
        biller="AquaCo",
    )
    after_cutoff_payment = _create_unknown_payment(
        db,
        make_customer,
        "reconciliation-after-cutoff-001",
        biller="TopUpNet",
    )
    before_hold = db.get(Hold, before_cutoff_payment.hold_id)
    after_hold = db.get(Hold, after_cutoff_payment.hold_id)
    cutoff = datetime.now(UTC) + timedelta(days=1)

    incomplete_items = process_settlement(
        db,
        biller="AquaCo",
        settlement_date=cutoff.date(),
        cutoff=cutoff,
        is_complete=False,
        rows=[],
    )
    after_cutoff_items = process_settlement(
        db,
        biller="TopUpNet",
        settlement_date=cutoff.date(),
        cutoff=datetime.now(UTC) - timedelta(days=1),
        is_complete=True,
        rows=[],
    )

    db.refresh(before_cutoff_payment)
    db.refresh(after_cutoff_payment)
    db.refresh(before_hold)
    db.refresh(after_hold)

    assert before_cutoff_payment.status == PaymentStatus.UNKNOWN
    assert after_cutoff_payment.status == PaymentStatus.UNKNOWN
    assert before_hold.status == HoldStatus.ACTIVE
    assert after_hold.status == HoldStatus.ACTIVE
    assert incomplete_items == []
    assert after_cutoff_items == []


def test_completed_payment_missing_from_file_is_flagged_only(
    db, make_customer
):
    payment = _create_completed_payment(
        db, make_customer, "reconciliation-completed-missing-001"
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
    cutoff = datetime.now(UTC) + timedelta(days=1)

    items = process_settlement(
        db,
        biller="ElectroCo",
        settlement_date=cutoff.date(),
        cutoff=cutoff,
        is_complete=True,
        rows=[],
    )

    db.refresh(payment)
    db.refresh(hold)
    ledger_after = db.scalars(
        select(LedgerEntry)
        .where(LedgerEntry.wallet_id == payment.wallet_id)
        .order_by(LedgerEntry.id)
    ).all()

    assert payment.status == PaymentStatus.COMPLETED
    assert hold.status == HoldStatus.CAPTURED
    assert [
        (entry.id, entry.entry_type, entry.amount, entry.hold_id)
        for entry in ledger_after
    ] == ledger_snapshot
    assert len(items) == 1
    assert items[0].result == ReconciliationResult.MISSING
    assert items[0].review_status == ReviewStatus.OPEN


def test_completed_payment_amount_difference_is_flagged_only(
    db, make_customer
):
    payment = _create_completed_payment(
        db, make_customer, "reconciliation-amount-mismatch-001"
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
    now = datetime.now(UTC)

    items = process_settlement(
        db,
        biller="ElectroCo",
        settlement_date=now.date(),
        cutoff=now + timedelta(days=1),
        is_complete=True,
        rows=[
            {
                "external_reference": payment.external_reference,
                "amount": "425.00",
                "transaction_date": now,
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

    assert payment.status == PaymentStatus.COMPLETED
    assert hold.status == HoldStatus.CAPTURED
    assert [
        (entry.id, entry.entry_type, entry.amount, entry.hold_id)
        for entry in ledger_after
    ] == ledger_snapshot
    assert items[0].result == ReconciliationResult.AMOUNT_MISMATCH
    assert items[0].review_status == ReviewStatus.OPEN
    assert "350.00" in items[0].discrepancy_reason
    assert "425.00" in items[0].discrepancy_reason


def test_unknown_external_reference_is_flagged_unmatched(db):
    now = datetime.now(UTC)
    items = process_settlement(
        db,
        biller="ElectroCo",
        settlement_date=now.date(),
        cutoff=now + timedelta(days=1),
        is_complete=True,
        rows=[
            {
                "external_reference": "not-in-paylink",
                "amount": "350.00",
                "transaction_date": now,
            }
        ],
    )

    assert len(items) == 1
    assert items[0].payment_id is None
    assert items[0].result == ReconciliationResult.UNMATCHED
    assert items[0].review_status == ReviewStatus.OPEN


@pytest.mark.parametrize("resolution", ("completed", "failed"))
def test_duplicate_settlement_upload_does_not_repeat_money_changes(
    db, make_customer, resolution
):
    payment = _create_unknown_payment(
        db, make_customer, f"reconciliation-replay-{resolution}-001"
    )
    hold = db.get(Hold, payment.hold_id)
    now = datetime.now(UTC)
    rows = (
        [
            {
                "external_reference": payment.external_reference,
                "amount": "350.00",
                "transaction_date": now,
            }
        ]
        if resolution == "completed"
        else []
    )
    settlement_date = now.date()
    cutoff = now + timedelta(days=1)

    process_settlement(
        db,
        biller="ElectroCo",
        settlement_date=settlement_date,
        cutoff=cutoff,
        is_complete=True,
        rows=rows,
    )
    ledger_before_replay = db.scalars(
        select(LedgerEntry)
        .where(LedgerEntry.wallet_id == payment.wallet_id)
        .order_by(LedgerEntry.id)
    ).all()
    ledger_snapshot = [
        (entry.id, entry.entry_type, entry.amount, entry.hold_id)
        for entry in ledger_before_replay
    ]
    status_after_first_run = payment.status
    hold_status_after_first_run = hold.status

    with pytest.raises(SettlementAlreadyExistsError):
        process_settlement(
            db,
            biller="ElectroCo",
            settlement_date=settlement_date,
            cutoff=cutoff,
            is_complete=True,
            rows=rows,
        )

    db.refresh(payment)
    db.refresh(hold)
    ledger_after_replay = db.scalars(
        select(LedgerEntry)
        .where(LedgerEntry.wallet_id == payment.wallet_id)
        .order_by(LedgerEntry.id)
    ).all()
    assert payment.status == status_after_first_run
    assert hold.status == hold_status_after_first_run
    assert [
        (entry.id, entry.entry_type, entry.amount, entry.hold_id)
        for entry in ledger_after_replay
    ] == ledger_snapshot
    assert sum(
        entry.entry_type == LedgerEntryType.DEBIT
        for entry in ledger_after_replay
    ) == (resolution == "completed")
    assert sum(
        entry.entry_type == LedgerEntryType.RELEASE
        for entry in ledger_after_replay
    ) == (resolution == "failed")


def test_parse_settlement_csv_accepts_required_format():
    rows = parse_settlement_csv(
        "external_reference,amount,transaction_date\n"
        "payment-001,350.00,2026-12-16T12:30:00+02:00\n"
    )

    assert len(rows) == 1
    assert rows[0].external_reference == "payment-001"
    assert rows[0].amount == Decimal("350.00")
    assert rows[0].transaction_date.utcoffset() == timedelta(hours=2)


@pytest.mark.parametrize(
    "content",
    (
        "reference,amount,transaction_date\nref-1,1.00,2026-12-16T12:00:00+00:00\n",
        "external_reference,amount,transaction_date\nref-1,abc,2026-12-16T12:00:00+00:00\n",
        "external_reference,amount,transaction_date\nref-1,-1.00,2026-12-16T12:00:00+00:00\n",
        "external_reference,amount,transaction_date\nref-1,1.00,2026-12-16T12:00:00+00:00\nref-1,1.00,2026-12-16T12:00:00+00:00\n",
        "external_reference,amount,transaction_date\nref-1,1.00,2026-12-16T12:00:00\n",
    ),
)
def test_parse_settlement_csv_rejects_invalid_data(content):
    with pytest.raises(InvalidSettlementError):
        parse_settlement_csv(content)


def test_invalid_settlement_rows_save_nothing(db):
    now = datetime.now(UTC)
    duplicate_rows = [
        {
            "external_reference": "duplicate-reference",
            "amount": "1.00",
            "transaction_date": now,
        },
        {
            "external_reference": "duplicate-reference",
            "amount": "2.00",
            "transaction_date": now,
        },
    ]

    with pytest.raises(InvalidSettlementError):
        process_settlement(
            db,
            biller="ElectroCo",
            settlement_date=now.date(),
            cutoff=now + timedelta(days=1),
            is_complete=True,
            rows=duplicate_rows,
        )

    assert db.query(SettlementFile).count() == 0


def _upload_csv(
    client,
    content=(
        "external_reference,amount,transaction_date\n"
        "unknown-ref,10.00,2026-12-16T12:00:00+00:00\n"
    ),
):
    return client.post(
        "/reconciliation/settlements",
        data={
            "biller": "ElectroCo",
            "settlement_date": "2026-12-16",
            "is_complete": "true",
        },
        files={"file": ("settlement.csv", content, "text/csv")},
    )


def test_upload_returns_created_summary_and_report(client):
    response = _upload_csv(client)

    assert response.status_code == 201
    summary = response.json()
    assert summary["settlement_id"] > 0
    assert summary["counts_by_result"]["UNMATCHED"] == 1
    assert sum(summary["counts_by_result"].values()) == 1
    assert summary["automatic_changes"] == 0

    report = client.get(
        f"/reconciliation/settlements/{summary['settlement_id']}/report"
    )
    assert report.status_code == 200
    report_item = report.json()[0]
    assert report_item["external_reference"] == "unknown-ref"
    assert report_item["result"] == "UNMATCHED"
    assert report_item["expected_amount"] is None
    assert report_item["file_amount"] == "10.00"
    assert report_item["discrepancy_reason"] is None
    assert report_item["review_status"] == "OPEN"


def test_second_upload_for_biller_and_date_returns_conflict(client):
    first = _upload_csv(client)
    second = _upload_csv(client)

    assert first.status_code == 201
    assert second.status_code == 409


def test_bad_csv_returns_422_and_saves_no_records(client, test_db):
    response = _upload_csv(
        client,
        "reference,amount,transaction_date\n"
        "unknown-ref,10.00,2026-12-16T12:00:00+00:00\n",
    )

    assert response.status_code == 422
    with test_db() as db:
        assert db.scalars(select(SettlementFile)).all() == []
        assert db.scalars(select(SettlementRecord)).all() == []
        assert db.scalars(select(ReconciliationItem)).all() == []


def test_unknown_settlement_report_returns_404(client):
    response = client.get("/reconciliation/settlements/999999/report")

    assert response.status_code == 404


def test_review_requires_reason_and_persists_review(client, test_db):
    upload = _upload_csv(client)
    settlement_id = upload.json()["settlement_id"]
    report = client.get(
        f"/reconciliation/settlements/{settlement_id}/report"
    )
    item_id = report.json()[0]["id"]

    missing_reason = client.post(
        f"/reconciliation/items/{item_id}/review",
        json={"reviewer": "support-1"},
    )
    assert missing_reason.status_code == 422

    reviewed = client.post(
        f"/reconciliation/items/{item_id}/review",
        json={"reviewer": "support-1", "reason": "Checked biller file"},
    )
    assert reviewed.status_code == 200
    assert reviewed.json()["review_status"] == "REVIEWED"
    assert reviewed.json()["reviewed_by"] == "support-1"
    assert reviewed.json()["reviewed_reason"] == "Checked biller file"
    with test_db() as db:
        audit = db.scalar(
            select(AuditLog).where(
                AuditLog.action == "reconciliation.item.reviewed"
            )
        )
        assert audit is not None
        assert audit.actor_type == "support"
        assert audit.actor_id == "support-1"
        assert audit.reason == "Checked biller file"
        assert '"old_review_status": "OPEN"' in audit.details
        assert '"new_review_status": "REVIEWED"' in audit.details


def test_reconciliation_migration_is_single_head_after_notifications():
    script = ScriptDirectory.from_config(Config("alembic.ini"))
    heads = script.get_revisions("heads")

    assert len(heads) == 1
    ancestors = {
        revision.revision
        for revision in script.iterate_revisions(heads[0].revision, "base")
    }
    assert {"c4d2e6606a91", "b06f8e3b4a3f"} <= ancestors
