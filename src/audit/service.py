import json

from sqlalchemy import select
from sqlalchemy.orm import Session

from src.accounts.models import AgentLedgerEntry, Hold, LedgerEntry, Wallet
from src.audit import repository
from src.audit.models import AuditLog
from src.payments.exceptions import PaymentNotFoundError
from src.payments.models import Payment


class AuditConsistencyError(AssertionError):
    pass


def list_audit_records(
    db: Session,
    *,
    payment_id: int | None = None,
    account_id: int | None = None,
    limit: int = 100,
    offset: int = 0,
) -> list[AuditLog]:
    if payment_id is not None and db.get(Payment, payment_id) is None:
        raise PaymentNotFoundError("Payment not found")
    return repository.list_audit_records(
        db,
        payment_id=payment_id,
        account_id=account_id,
        limit=limit,
        offset=offset,
    )


def get_audit_record(db: Session, audit_id: int) -> AuditLog | None:
    return repository.get_audit_record(db, audit_id)


def record_action(
    db: Session,
    *,
    actor_type: str,
    actor_id: str | None,
    action: str,
    reason: str,
    account_id: int | None = None,
    payment_id: int | None = None,
    details: dict | None = None,
) -> AuditLog:
    record = AuditLog(
        actor_type=actor_type,
        actor_id=actor_id,
        action=action,
        reason=reason,
        account_id=account_id,
        payment_id=payment_id,
        details=json.dumps(details, sort_keys=True) if details is not None else None,
    )
    return repository.add_audit_record(db, record)


def assert_ledger_audit_consistency(
    db: Session, *, account_ids: list[int] | None = None
) -> dict[str, int]:
    source_queries = {
        "ledger_entries": select(LedgerEntry.id).join(
            Wallet, Wallet.id == LedgerEntry.wallet_id
        ),
        "agent_ledger_entries": select(AgentLedgerEntry.id).join(
            Payment, Payment.id == AgentLedgerEntry.payment_id
        ),
        "holds": select(Hold.id).join(Wallet, Wallet.id == Hold.wallet_id),
    }
    if account_ids is not None:
        source_queries["ledger_entries"] = source_queries[
            "ledger_entries"
        ].where(Wallet.customer_id.in_(account_ids))
        source_queries["agent_ledger_entries"] = source_queries[
            "agent_ledger_entries"
        ].where(Payment.customer_id.in_(account_ids))
        source_queries["holds"] = source_queries["holds"].where(
            Wallet.customer_id.in_(account_ids)
        )

    audit_columns = {
        "ledger_entries": AuditLog.ledger_entry_id,
        "agent_ledger_entries": AuditLog.agent_ledger_entry_id,
        "holds": AuditLog.hold_created_id,
    }
    source_ids = {
        key: set(db.scalars(query).all())
        for key, query in source_queries.items()
    }
    audit_ids = {}
    for key, column in audit_columns.items():
        query = select(column).where(column.is_not(None))
        if account_ids is not None:
            query = query.where(column.in_(source_ids[key]))
        audit_ids[key] = set(db.scalars(query).all())

    summary = {
        "source_count": sum(len(ids) for ids in source_ids.values()),
        "audit_count": sum(len(ids) for ids in audit_ids.values()),
        "missing_count": sum(
            len(source_ids[key] - audit_ids[key]) for key in source_ids
        ),
        "unexpected_count": sum(
            len(audit_ids[key] - source_ids[key]) for key in source_ids
        ),
    }
    summary.update(
        {f"source_{key}": len(value) for key, value in source_ids.items()}
    )
    summary.update(
        {f"audit_{key}": len(value) for key, value in audit_ids.items()}
    )
    if source_ids != audit_ids:
        raise AuditConsistencyError(json.dumps(summary, sort_keys=True))
    return summary
