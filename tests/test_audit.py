from decimal import Decimal

import pytest
from sqlalchemy import select

from src.accounts.models import LedgerEntry, Wallet
from src.audit.models import AuditLog
from src.audit.service import assert_ledger_audit_consistency


def test_each_ledger_entry_has_audit_record(db_session, make_customer):
    customer = make_customer("100.00")
    wallet = db_session.scalar(
        select(Wallet).where(Wallet.customer_id == customer.id)
    )
    entry = db_session.scalar(
        select(LedgerEntry).where(LedgerEntry.wallet_id == wallet.id)
    )

    record = db_session.scalar(
        select(AuditLog).where(AuditLog.ledger_entry_id == entry.id)
    )

    assert record is not None
    assert record.action == "wallet.top_up"
    assert record.amount == Decimal("100.00")
    assert record.account_id == customer.id
    assert record.actor_type == "customer"


@pytest.mark.parametrize("mutation", ["update", "delete"])
def test_audit_record_mutation_is_rejected(
    db_session, make_customer, mutation
):
    make_customer("100.00")
    record = db_session.scalar(select(AuditLog))
    if mutation == "update":
        record.reason = "altered"
    else:
        db_session.delete(record)

    with pytest.raises(ValueError, match="append-only"):
        db_session.flush()
    db_session.rollback()


def test_ledger_rollback_also_rolls_back_audit_record(
    db_session, make_customer
):
    customer = make_customer("100.00")
    wallet = db_session.scalar(
        select(Wallet).where(Wallet.customer_id == customer.id)
    )
    entry = LedgerEntry(
        wallet_id=wallet.id,
        entry_type="CREDIT",
        amount=Decimal("7.25"),
    )
    db_session.add(entry)
    db_session.flush()
    entry_id = entry.id

    audit = db_session.scalar(
        select(AuditLog).where(AuditLog.ledger_entry_id == entry_id)
    )
    assert audit is not None

    db_session.rollback()

    assert db_session.scalar(
        select(AuditLog).where(AuditLog.ledger_entry_id == entry_id)
    ) is None


def test_ledger_audit_consistency_check_matches_account(db_session, make_customer):
    customer = make_customer("100.00")

    result = assert_ledger_audit_consistency(
        db_session, account_ids=[customer.id]
    )

    assert result["missing_count"] == 0
    assert result["source_count"] == result["audit_count"]
