# ADR 0001: Architecture style

- **Status:** Accepted
- **Date:** 2026-12-16

## Context

PayLink is a three-week student project whose largest technical risk is money
correctness: duplicated charges, negative balances, and inconsistent holds or
ledger entries. The repository currently runs one FastAPI application, with
separate migration, notification-worker, event-relay, and reconciliation
consumer processes in Docker Compose. The source is divided into modules but
shares a Python runtime and PostgreSQL database.

## Options considered

### Layered modular monolith (chosen)

- **Pros:** one repository and deployment unit for the API; modules can call
  application services directly; database transactions can include payment,
  wallet, notification, and outbox records; fits the short delivery window.
- **Cons:** modules are not isolated by process or schema; direct imports can
  cross ownership boundaries; one API release affects the whole application.

### Microservices per module

- **Pros:** independent deployments, scaling, and runtime boundaries.
- **Cons:** distributed transactions and network failures complicate wallet
  correctness; requires service discovery, security, observability, and more
  deployment work than this team can validate in three weeks.

### Hexagonal architecture

- **Pros:** explicit ports and adapters can isolate domain logic from SQL,
  HTTP, and biller integrations; easier to replace infrastructure behind ports.
- **Cons:** requires more interfaces and wiring across the whole codebase; it
  does not by itself define service deployment boundaries or remove shared data.

## Decision

Use the layered modular monolith already implemented: FastAPI routers call
module services, which use repositories and SQLAlchemy models. Biller adapters
implement `BillerGateway`. Keep the payment, wallet, and ledger operations in
the same database transaction where the current services do so. Notifications
evolved from persisted records plus a separate polling worker to also enqueue
outbox events for RabbitMQ; reconciliation still parses, matches, and resolves
payments synchronously in the API transaction, while its event consumer only
logs completion events today.

## Consequences

This is simpler to test and deploy for the course and preserves local database
atomicity. It retains compile-time import coupling and a shared database, so
module boundaries are conventions rather than enforced isolation. Broker
consumers do not make reconciliation asynchronous. If the project grows beyond
one team or needs independent release/scaling, first extract a module behind a
stable API and data contract, then measure whether service separation is worth
the operational and consistency cost. We would not split services before
characterizing wallet transaction behavior under load and failure.
