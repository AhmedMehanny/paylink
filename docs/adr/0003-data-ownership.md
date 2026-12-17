# ADR 0003: Data ownership

- **Status:** Accepted
- **Date:** 2026-12-16

## Context

All SQLAlchemy models use the shared `Base` and all migrations apply to one
PostgreSQL database. Tables have logical ownership by source module, but
foreign keys and cross-module queries currently span those boundaries.

## Options considered

### One PostgreSQL schema with logical module ownership (chosen)

- **Pros:** one transaction can protect payment, hold, ledger, notification,
  and outbox writes; simple local Compose and migration workflow.
- **Cons:** ownership is conventional; foreign keys and direct model access
  make a future split costly; one database outage affects every module.

### Database per module

- **Pros:** stronger data isolation and independent scaling/retention.
- **Cons:** cross-database payment and wallet atomicity would require a saga or
  other distributed consistency protocol, which increases financial risk.

### Event-sourced ledger as the system of record

- **Pros:** append-only financial history and replayable projections.
- **Cons:** event versioning, replay, correction, and projection rebuilds add
  complexity; the existing implementation is not event sourced.

## Decision

Keep one PostgreSQL schema and assign logical ownership as follows:

| Owning module | Tables in current models/migrations |
| --- | --- |
| Accounts | `customers`, `wallets`, `ledger_entries`, `holds`, `agents` |
| Payments | `payments`, `payment_events`, `idempotency_keys` |
| Notifications | `notifications`, `notification_attempts` |
| Reconciliation | `settlement_files`, `settlement_records`, `reconciliation_items` |
| Events | `outbox_events` |
| Fees / shared | No owned tables in current model files |

The ledger entries are append-oriented financial records. Wallet available and
held balances are calculated from ledger entries and active holds by the
Accounts repository; the `wallets` row stores identity/status/tier, not cached
balance columns. This distinction is important: the repository does not
implement a fully event-sourced domain, because mutable payment, hold, and
notification rows remain authoritative for their own state.

## Consequences

Same-database transactions protect local financial invariants and keep the
student deployment small. Cross-module foreign keys and reads are known debt:
Payments operates on Accounts wallet/hold/ledger models and functions; Accounts
transaction history joins the Payments model; Notifications reads Customer
and Payment; Reconciliation reads and changes Payment through its service.
There is no separate audit-record table in the current model set. If services
are split later, first define ownership APIs and an explicit transfer/saga
strategy; do not move wallet or ledger writes across a network call casually.
