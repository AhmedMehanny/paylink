import json
from typing import Any

from sqlalchemy import event, insert, select
from sqlalchemy.engine import Connection
from sqlalchemy.orm import Mapper

from src.accounts.models import (
    AgentLedgerEntry,
    AgentWallet,
    Hold,
    LedgerEntry,
    Wallet,
)
from src.audit.context import AuditActor, current_actor
from src.audit.models import AuditLog
from src.payments.models import Payment


def _insert_audit(connection: Connection, values: dict[str, Any]) -> None:
    connection.execute(insert(AuditLog.__table__).values(**values))


def _wallet_context(connection: Connection, wallet_id: int):
    return connection.execute(
        select(Wallet.customer_id).where(Wallet.id == wallet_id)
    ).scalar_one_or_none()


def _payment_for_hold(connection: Connection, hold_id: int | None):
    if hold_id is None:
        return None
    return connection.execute(
        select(
            Payment.id,
            Payment.customer_id,
            Payment.agent_id,
            Payment.status,
            Payment.failure_reason,
        ).where(Payment.hold_id == hold_id)
    ).mappings().first()


def _actor_for_money(
    connection: Connection,
    *,
    account_id: int | None,
    payment: Any = None,
    agent_id: int | None = None,
) -> AuditActor:
    actor = current_actor()
    if actor is not None:
        return actor
    if agent_id is not None:
        return AuditActor("agent", str(agent_id))
    if payment is not None and payment["agent_id"] is not None:
        return AuditActor("agent", str(payment["agent_id"]))
    if account_id is not None:
        return AuditActor("customer", str(account_id))
    return AuditActor("system", None)


@event.listens_for(LedgerEntry, "after_insert")
def audit_ledger_entry(
    _mapper: Mapper,
    connection: Connection,
    entry: LedgerEntry,
) -> None:
    account_id = _wallet_context(connection, entry.wallet_id)
    payment = _payment_for_hold(connection, entry.hold_id)
    entry_type = getattr(
        entry.entry_type,
        "name",
        str(entry.entry_type).rsplit(".", 1)[-1].upper(),
    )
    action = {
        "CREDIT": "wallet.top_up",
        "DEBIT": "payment.capture",
        "RELEASE": "payment.release",
    }.get(entry_type, "wallet.ledger_entry")
    reason = {
        "CREDIT": "Wallet funds credited",
        "DEBIT": "Reserved wallet funds captured",
        "RELEASE": "Reserved wallet funds released",
    }.get(entry_type, "Wallet ledger entry recorded")
    if payment is not None and payment["failure_reason"]:
        reason = str(payment["failure_reason"])
    if payment is not None:
        account_id = payment["customer_id"]
    actor = _actor_for_money(connection, account_id=account_id, payment=payment)
    _insert_audit(
        connection,
        {
            "actor_type": actor.actor_type,
            "actor_id": actor.actor_id,
            "action": action,
            "reason": actor.reason or reason,
            "amount": entry.amount,
            "account_id": account_id,
            "wallet_id": entry.wallet_id,
            "payment_id": payment["id"] if payment is not None else None,
            "hold_id": entry.hold_id,
            "ledger_entry_id": entry.id,
            "details": json.dumps({"entry_type": entry_type}, sort_keys=True),
        },
    )


@event.listens_for(AgentLedgerEntry, "after_insert")
def audit_agent_ledger_entry(
    _mapper: Mapper,
    connection: Connection,
    entry: AgentLedgerEntry,
) -> None:
    agent_id = connection.execute(
        select(AgentWallet.agent_id).where(
            AgentWallet.id == entry.agent_wallet_id
        )
    ).scalar_one()
    payment = connection.execute(
        select(Payment.id, Payment.customer_id, Payment.agent_id).where(
            Payment.id == entry.payment_id
        )
    ).mappings().one()
    actor = _actor_for_money(
        connection,
        account_id=payment["customer_id"],
        payment=payment,
        agent_id=agent_id,
    )
    _insert_audit(
        connection,
        {
            "actor_type": actor.actor_type,
            "actor_id": actor.actor_id,
            "action": "agent.commission",
            "reason": actor.reason or "Agent commission credited",
            "amount": entry.amount,
            "account_id": payment["customer_id"],
            "payment_id": entry.payment_id,
            "agent_ledger_entry_id": entry.id,
            "details": json.dumps({"agent_id": agent_id}, sort_keys=True),
        },
    )


@event.listens_for(Hold, "after_insert")
def audit_hold_created(
    _mapper: Mapper,
    connection: Connection,
    hold: Hold,
) -> None:
    account_id = _wallet_context(connection, hold.wallet_id)
    actor = _actor_for_money(connection, account_id=account_id)
    _insert_audit(
        connection,
        {
            "actor_type": actor.actor_type,
            "actor_id": actor.actor_id,
            "action": "wallet.hold",
            "reason": actor.reason or "Wallet funds reserved",
            "amount": hold.amount,
            "account_id": account_id,
            "wallet_id": hold.wallet_id,
            "hold_id": hold.id,
            "hold_created_id": hold.id,
        },
    )


@event.listens_for(AuditLog, "before_update")
def reject_audit_update(_mapper: Mapper, _connection: Connection, _target) -> None:
    raise ValueError("Audit records are append-only")


@event.listens_for(AuditLog, "before_delete")
def reject_audit_delete(_mapper: Mapper, _connection: Connection, _target) -> None:
    raise ValueError("Audit records are append-only")
