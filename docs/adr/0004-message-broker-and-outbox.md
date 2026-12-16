# ADR 0004: Message broker and outbox

- **Status:** Accepted
- **Date:** 2026-12-16

## Context

Payment outcome notifications and completed-settlement events need to survive
process or broker restarts without making the core database write depend on
RabbitMQ availability. The API and worker also run in a local Compose stack.

## Options considered

### Transactional outbox plus RabbitMQ (chosen)

- **Pros:** business rows and event are written in one PostgreSQL transaction;
  a separate relay retries publication; RabbitMQ durable queues support
  separate consumers.
- **Cons:** adds broker configuration, relay/consumer processes, operational
  monitoring, and duplicate-delivery handling. Delivery is not exactly once.

### In-process event bus only

- **Pros:** minimal setup and no broker dependency.
- **Cons:** events disappear on process exit and cannot reliably reach a
  separately running worker.

### Redis Streams

- **Pros:** persistent streams and consumer groups in a familiar Redis service.
- **Cons:** adds another service and consumer recovery model; the project
  already chose RabbitMQ and has no Redis operations need.

### Kafka

- **Pros:** partitioned logs and replay make it suitable for high-volume event
  histories and multiple downstream consumers.
- **Cons:** cluster operations and partitioning are disproportionate to this
  project's two event types and current event volume.

### Publish directly inside the request

- **Pros:** simple apparent request-to-message flow and no relay polling.
- **Cons:** the database transaction and broker publish cannot commit
  atomically; one can succeed while the other fails, losing or duplicating
  business events.

## Decision

Use the database outbox and RabbitMQ. The producer calls `add_event` in the
active SQL transaction. A relay selects unpublished rows oldest first, uses
PostgreSQL `FOR UPDATE SKIP LOCKED`, publishes persistent messages with
publisher confirms, and then marks rows published. Consumers use durable
queues and manual acknowledgements. Notification processing checks that a
notification is still Pending before attempting delivery; polling remains a
retry scheduler and fallback, including when `BROKER_URL` is unset. The
reconciliation consumer logs and acknowledges its events today; future
side-effecting consumers must be idempotent.

Delivery is **at least once**. If broker publication succeeds but saving
`published_at` does not, the relay can send the same event again. If RabbitMQ
is down, events remain in PostgreSQL and the relay retries with backoff; the
API's producers write only to PostgreSQL. Notification polling remains
available as a safety net.

## Consequences

The outbox closes the database/broker dual-write gap, but does not guarantee
exactly-once effects. Consumer idempotency, queue depth, unpublished-event age,
and dead-letter messages need operational attention. The Compose credentials
are development-only. If a future deployment has a managed broker, retain the
outbox and verify reconnect, duplicate delivery, and recovery behavior rather
than assuming broker availability.
