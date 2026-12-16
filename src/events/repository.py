from sqlalchemy import select
from sqlalchemy.orm import Session

from src.events.models import OutboxEvent


def get_unpublished(db: Session, limit: int) -> list[OutboxEvent]:
    statement = (
        select(OutboxEvent)
        .where(OutboxEvent.published_at.is_(None))
        .order_by(OutboxEvent.created_at, OutboxEvent.id)
        .limit(limit)
    )
    if db.get_bind().dialect.name == "postgresql":
        statement = statement.with_for_update(skip_locked=True)
    return list(db.scalars(statement).all())
