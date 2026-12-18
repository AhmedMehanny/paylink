from sqlalchemy import and_, or_, select
from sqlalchemy.orm import Session

from src.audit.models import AuditLog
from src.payments.models import Payment


def list_audit_records(
    db: Session,
    *,
    payment_id: int | None = None,
    account_id: int | None = None,
    limit: int = 100,
    offset: int = 0,
) -> list[AuditLog]:
    statement = select(AuditLog)
    filters = []
    if account_id is not None:
        filters.append(AuditLog.account_id == account_id)
    if payment_id is not None:
        payment_holds = select(Payment.hold_id).where(Payment.id == payment_id)
        filters.append(
            or_(
                AuditLog.payment_id == payment_id,
                AuditLog.hold_id.in_(payment_holds),
            )
        )
    if filters:
        statement = statement.where(and_(*filters))
    statement = statement.order_by(AuditLog.created_at, AuditLog.id)
    return list(db.scalars(statement.limit(limit).offset(offset)).all())


def get_audit_record(db: Session, audit_id: int) -> AuditLog | None:
    return db.get(AuditLog, audit_id)


def add_audit_record(db: Session, record: AuditLog) -> AuditLog:
    db.add(record)
    db.flush()
    return record
