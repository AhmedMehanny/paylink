import json
import logging
import os
import time
from datetime import UTC, datetime

from src.events.publisher import declare_event_exchange, open_connection, publish_event
from src.events.repository import get_unpublished
from src.shared.database import SessionLocal

logger = logging.getLogger(__name__)
BATCH_SIZE = int(os.getenv("EVENT_RELAY_BATCH_SIZE", "100"))
POLL_INTERVAL_SECONDS = float(os.getenv("EVENT_RELAY_POLL_SECONDS", "2"))
MAX_BACKOFF_SECONDS = 30


def relay_once(broker_url: str) -> int:
    connection = open_connection(broker_url)
    try:
        channel = connection.channel()
        declare_event_exchange(channel)
        db = SessionLocal()
        try:
            events = get_unpublished(db, BATCH_SIZE)
            for event in events:
                event.publish_attempts += 1
                try:
                    publish_event(
                        channel,
                        event.routing_key,
                        json.loads(event.payload),
                    )
                except Exception:
                    db.commit()
                    raise
                event.published_at = datetime.now(UTC)
            db.commit()
            return len(events)
        finally:
            db.close()
    finally:
        if connection.is_open:
            connection.close()


def run_relay() -> None:
    logging.basicConfig(level=os.getenv("LOG_LEVEL", "INFO"))
    broker_url = os.getenv("BROKER_URL")
    if not broker_url:
        logger.info("BROKER_URL is unset; event relay is disabled")
        return

    failures = 0
    while True:
        try:
            relay_once(broker_url)
            failures = 0
            time.sleep(POLL_INTERVAL_SECONDS)
        except Exception:
            failures += 1
            delay = min(2 ** (failures - 1), MAX_BACKOFF_SECONDS)
            logger.exception("Event relay failed; retrying in %s seconds", delay)
            time.sleep(delay)


if __name__ == "__main__":
    run_relay()
