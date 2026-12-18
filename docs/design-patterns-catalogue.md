# Design patterns catalogue

This catalogue names patterns visible in the current source tree and explains where they help and what to watch. References use repository paths so reviewers can verify each entry.

| Pattern | Where it appears | How PayLink uses it | Benefit and limitation |
| --- | --- | --- | --- |
| Adapter | `src/billers/gateway.py`, `src/billers/electroco.py`, `src/billers/aquaco.py`, `src/billers/topupnet.py` | Each provider translates PayLink's `BillerGateway.send` / `get_status` contract into its own HTTP or callback protocol. | Provider-specific details stay behind a shared contract. All adapters still make synchronous network calls in payment processing. |
| Strategy | `src/fees/rules.py` | `FixedFee`, `PercentageFee`, and `TieredFee` implement interchangeable fee calculations; `Promotion` can waive a configured biller's fee for inclusive Cairo dates. | Fee behavior can vary by configuration without branching through payment orchestration. Validate configuration and preserve Decimal rounding. |
| Simple factory | `src/fees/rules.py:rule_from_config` | Reads a rule type and builds the matching fee strategy. | Centralizes construction; it is a small factory function, not a separate GoF Factory Method hierarchy. |
| Registry / factory with cache | `src/billers/registry.py:get_gateway` | Maps biller names to environment-configured constructors and caches resolved gateways. | Adds provider wiring in one place. Cache invalidation and runtime configuration changes need deliberate handling. |
| Chain of Responsibility | `src/payments/service.py:FraudCheck`, `build_default_chain` | Amount range, daily limit, and velocity checks run in sequence and reject the request when a check raises. | Keeps checks composable and ordered. The current chain stops at the first rejection; order and shared transaction context matter. |
| State | `src/payments/models.py:PaymentState`, `apply_transition` | State objects declare permitted next statuses; `apply_transition` validates and applies payment transitions. | Makes illegal lifecycle transitions explicit. Status classes currently hold transition rules, while persistence and side effects remain in services. |
| Observer / persistence hooks | `src/audit/listeners.py` | SQLAlchemy `after_insert` listeners append audit records for ledger entries, agent ledger entries, and holds in the same database connection/transaction. | Captures audit rows with financial writes atomically. ORM hooks do not cover writes that bypass SQLAlchemy; actor attribution also depends on request context. |
| Dependency injection | `src/payments/router.py`, `src/payments/service.py` | FastAPI dependencies provide the gateway resolver and fee calculator to the payment route; the service accepts them as arguments. | Lets the orchestration use replaceable collaborators in tests and at runtime without owning their construction. |
| Transactional outbox (messaging pattern) | `src/events/outbox.py`, `src/events/publisher.py`, `src/events/relay.py` | Domain work records events in PostgreSQL and a relay publishes them to RabbitMQ. | Avoids committing domain state without also persisting the event for delivery. It introduces retries, duplicate delivery, and eventual-consistency concerns; consumers must be idempotent. |

## Pattern boundaries

These patterns support a modular monolith; they do not make the modules independent services. Payment, wallet, audit, and outbox records share a database transaction. Biller and notification provider calls cross process boundaries, while several module services still import repositories or models directly. Keep money-changing side effects inside the existing transaction boundaries and preserve idempotency when adding a handler or consumer.

## Review checklist for new patterns

- Point to the interface, concrete implementation, and construction or dispatch path.
- State which invariant the pattern protects and which responsibility remains elsewhere.
- For financial behavior, identify the transaction, idempotency key, retry behavior, and audit record.
- Add a new abstraction only when it replaces real variation or isolates a changing dependency.
