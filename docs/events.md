# Events and transactional outbox

## Event catalogue

All messages are published to the durable topic exchange `paylink.events`.
Payloads are JSON objects stored as JSON text in `outbox_events`.

| Routing key | Payload | Producer | Consumer |
| --- | --- | --- | --- |
| `notification.requested` | `{"notification_id": 42}` | `enqueue_payment_notifications`, in the payment transaction | Durable queue `notifications.send`; the notification worker attempts delivery using the existing service |
| `reconciliation.completed` | `{"settlement_id": 12, "biller": "ElectroCo", "settlement_date": "2026-12-16", "counts_by_result": {"MATCHED": 1}, "automatic_changes": 0}` | `process_settlement`, in the settlement transaction | Durable queue `reconciliation.events`; the consumer writes one structured log line and acknowledges |

The reconciliation consumer is currently an extension point for later
consumers such as support alerts. Settlement matching and automatic payment
resolution still run synchronously in the API request. This keeps the upload
summary accurate at response time, preserves the existing API behavior, and
avoids moving the tested reconciliation transaction into a background job.

## Outbox and delivery guarantees

`add_event(db, routing_key, payload)` serializes the payload, adds an
`OutboxEvent`, and flushes it without committing. The caller's transaction
therefore commits or rolls back its business rows and event together. Failed
settlement uploads do not leave completion events behind.

The `event-relay` reads unpublished rows oldest first, in batches of 100.
PostgreSQL uses `FOR UPDATE SKIP LOCKED`, so multiple relay instances can
work without claiming the same rows. The relay publishes persistent messages
with publisher confirms, then records `published_at`. Failed publications
increment `publish_attempts`; the relay logs and retries with exponential
backoff capped at 30 seconds. If RabbitMQ is down, rows remain unpublished in
the database. Payment requests and notification delivery do not depend on a
broker connection.

Delivery is **at least once**, not exactly once. If the relay publishes a
message and stops before saving `published_at`, it may publish that event
again after restart. Notification handling checks that the notification is
still `Pending` before using the existing delivery/retry service; repeated
messages after a successful attempt are acknowledged without another attempt.
The worker's database poller remains the retry scheduler and safety net, and
it remains the only delivery path when `BROKER_URL` is unset. A shared lock
prevents the broker callback and polling loop in the same worker from
delivering the same due row concurrently.

The reconciliation consumer currently only logs and acknowledges events, so
replaying an event has no business side effect (a diagnostic log line may
repeat after redelivery). Any future consumer that changes business state
must deduplicate or otherwise be idempotent.

## Compose and configuration

`docker compose up --build` starts PostgreSQL, the API, migrations, the
notification worker, RabbitMQ, the outbox relay, and the reconciliation
consumer. The broker healthcheck gates the relay and reconciliation consumer;
the notification worker starts after migrations without waiting for RabbitMQ,
so its polling fallback can deliver notifications while the broker is down.

Compose sets `BROKER_URL=amqp://guest:guest@rabbitmq:5672/%2F` for the relay,
notification worker, and reconciliation consumer. It is intentionally absent
from the API and migration service: producers only write to the database
outbox. The client dependency is pinned as `pika==1.5.2` in
`requirements.txt`.

RabbitMQ host ports **5672** (AMQP) and **15672** (management UI) bind to
`127.0.0.1`. The UI is at <http://localhost:15672>, with local development
credentials `guest` / `guest`. The outbox tables are in PostgreSQL; queue
depth and consumer activity are visible in the UI under **Queues and
Streams**. For the notification route, inspect `notifications.send` and
`notifications.dead`; for settlement events, inspect `reconciliation.events`.

The Compose-only `docker/rabbitmq.conf` permits the default user on the
internal Compose network, because RabbitMQ restricts `guest` to loopback by
default. This and `guest` / `guest` are development-only settings; do not use
them outside this local stack. The user and project should replace them with
restricted credentials before any shared or production deployment.

`BROKER_URL` is optional for the app's Python processes. With it unset, imports
do not load Pika or try to connect, and the notification worker uses only its
existing database poller. In Compose, the three broker processes receive the
URL explicitly. Relay tuning is available through `EVENT_RELAY_BATCH_SIZE`
(default `100`) and `EVENT_RELAY_POLL_SECONDS` (default `2`). Notification
retries continue to use `NOTIFICATION_RETRY_INTERVAL_SECONDS` and the existing
worker poll interval.

## Out of scope

No payment, fee, limit, or retry behavior is moved to RabbitMQ. Reconciliation
matching itself is synchronous. The reconciliation consumer currently logs
events only; it does not send support alerts. Delivery is at least once, so
future consumers with side effects need idempotency. Broker credentials here
are local-development credentials, not production secrets.
