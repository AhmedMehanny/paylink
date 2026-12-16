import logging
import os
import threading
import time

from src.notifications.senders import build_mock_senders
from src.notifications.service import process_due_notifications
from src.shared.database import SessionLocal

logger = logging.getLogger(__name__)
POLL_INTERVAL_SECONDS = float(os.getenv("NOTIFICATION_WORKER_POLL_SECONDS", "5"))


def run_worker() -> None:
    logging.basicConfig(level=os.getenv("LOG_LEVEL", "INFO"))
    senders = build_mock_senders()
    delivery_lock = threading.Lock()
    logger.info("Notification worker started")

    broker_url = os.getenv("BROKER_URL")
    if broker_url:
        from src.events.consumers import run_notification_consumer

        threading.Thread(
            target=run_notification_consumer,
            args=(broker_url, senders, delivery_lock),
            daemon=True,
            name="notification-broker-consumer",
        ).start()

    while True:
        with delivery_lock:
            db = SessionLocal()
            try:
                process_due_notifications(db, senders)
            except Exception:
                db.rollback()
                logger.exception("Notification worker pass failed")
            finally:
                db.close()

        time.sleep(POLL_INTERVAL_SECONDS)


if __name__ == "__main__":
    run_worker()
