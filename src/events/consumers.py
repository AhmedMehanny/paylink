import json
import logging
import time
from threading import Lock
from typing import Any

from src.events.publisher import EVENT_EXCHANGE, open_connection
from src.notifications.models import Notification, NotificationStatus
from src.notifications.service import process_due_notifications
from src.shared.database import SessionLocal

logger = logging.getLogger(__name__)
NOTIFICATION_QUEUE = "notifications.send"
NOTIFICATION_DEAD_QUEUE = "notifications.dead"
RECONCILIATION_QUEUE = "reconciliation.events"


def run_notification_consumer(broker_url: str, senders, delivery_lock: Lock) -> None:
    failures = 0
    while True:
        connection = None
        try:
            connection = open_connection(broker_url)
            channel = connection.channel()
            channel.exchange_declare(
                exchange=EVENT_EXCHANGE, exchange_type="topic", durable=True
            )
            channel.queue_declare(queue=NOTIFICATION_DEAD_QUEUE, durable=True)
            channel.queue_declare(
                queue=NOTIFICATION_QUEUE,
                durable=True,
                arguments={
                    "x-dead-letter-exchange": "",
                    "x-dead-letter-routing-key": NOTIFICATION_DEAD_QUEUE,
                },
            )
            channel.queue_bind(
                exchange=EVENT_EXCHANGE,
                queue=NOTIFICATION_QUEUE,
                routing_key="notification.requested",
            )
            channel.basic_qos(prefetch_count=10)

            def on_message(ch, method, _properties, body):
                try:
                    event = json.loads(body)
                    notification_id = event["notification_id"]
                    if type(notification_id) is not int or notification_id < 1:
                        raise ValueError("notification_id must be a positive integer")
                    with delivery_lock:
                        db = SessionLocal()
                        try:
                            notification = db.get(Notification, notification_id)
                            if (
                                notification is not None
                                and notification.status == NotificationStatus.PENDING
                            ):
                                process_due_notifications(db, senders)
                        finally:
                            db.close()
                except Exception:
                    logger.exception("Notification event failed; dead-lettering")
                    ch.basic_nack(method.delivery_tag, requeue=False)
                else:
                    ch.basic_ack(method.delivery_tag)

            channel.basic_consume(
                queue=NOTIFICATION_QUEUE,
                on_message_callback=on_message,
                auto_ack=False,
            )
            logger.info("Consuming notification requests")
            failures = 0
            channel.start_consuming()
        except Exception:
            failures += 1
            delay = min(2 ** (failures - 1), 30)
            logger.exception("Notification consumer failed; retrying in %s seconds", delay)
            time.sleep(delay)
        finally:
            if connection is not None and connection.is_open:
                connection.close()


def run_reconciliation_consumer(broker_url: str) -> None:
    failures = 0
    while True:
        connection = None
        try:
            connection = open_connection(broker_url)
            channel = connection.channel()
            channel.exchange_declare(
                exchange=EVENT_EXCHANGE, exchange_type="topic", durable=True
            )
            channel.queue_declare(queue=RECONCILIATION_QUEUE, durable=True)
            channel.queue_bind(
                exchange=EVENT_EXCHANGE,
                queue=RECONCILIATION_QUEUE,
                routing_key="reconciliation.completed",
            )

            def on_message(ch, method, _properties, body):
                try:
                    payload: dict[str, Any] = json.loads(body)
                    logger.info(
                        json.dumps(
                            {
                                "event": "reconciliation.completed",
                                **payload,
                            },
                            sort_keys=True,
                            separators=(",", ":"),
                        )
                    )
                except Exception:
                    logger.exception("Invalid reconciliation event; discarding")
                ch.basic_ack(method.delivery_tag)

            channel.basic_consume(
                queue=RECONCILIATION_QUEUE,
                on_message_callback=on_message,
                auto_ack=False,
            )
            logger.info("Consuming reconciliation events")
            failures = 0
            channel.start_consuming()
        except Exception:
            failures += 1
            delay = min(2 ** (failures - 1), 30)
            logger.exception("Reconciliation consumer failed; retrying in %s seconds", delay)
            time.sleep(delay)
        finally:
            if connection is not None and connection.is_open:
                connection.close()
