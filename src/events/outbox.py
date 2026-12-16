import json
from typing import Any

from sqlalchemy.orm import Session

from src.events.models import OutboxEvent


def add_event(db: Session, routing_key: str, payload: dict[str, Any]) -> OutboxEvent:
    event = OutboxEvent(
        routing_key=routing_key,
        payload=json.dumps(payload, sort_keys=True, separators=(",", ":")),
    )
    db.add(event)
    db.flush()
    return event
