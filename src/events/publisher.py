import json
from typing import Any

EVENT_EXCHANGE = "paylink.events"


def open_connection(broker_url: str):
    import pika

    return pika.BlockingConnection(pika.URLParameters(broker_url))


def declare_event_exchange(channel) -> None:
    channel.exchange_declare(
        exchange=EVENT_EXCHANGE,
        exchange_type="topic",
        durable=True,
    )
    channel.confirm_delivery()


def publish_event(channel, routing_key: str, payload: dict[str, Any]) -> None:
    import pika

    confirmed = channel.basic_publish(
        exchange=EVENT_EXCHANGE,
        routing_key=routing_key,
        body=json.dumps(payload, sort_keys=True, separators=(",", ":")),
        properties=pika.BasicProperties(
            content_type="application/json",
            delivery_mode=2,
        ),
        mandatory=True,
    )
    if confirmed is False:
        raise RuntimeError(f"RabbitMQ did not confirm {routing_key}")
