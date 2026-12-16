# ADR 0002: How modules communicate

- **Status:** Accepted
- **Date:** 2026-12-16

## Context

The code is a modular monolith. Imports and SQL access show that some module
boundaries are already crossed. This record describes the current coupling,
including known debt, rather than an ideal future architecture.

## Options considered

### Direct in-process service calls (chosen for synchronous work)

- **Pros:** simple call and error flow; no network availability dependency;
  related wallet/payment changes can share a database transaction.
- **Cons:** imports expose internal models, exceptions, and repository APIs;
  callers can depend on implementation details of another module.

### Events through an outbox and broker

- **Pros:** writes the event with the business transaction; consumers can run
  separately and recover after a broker outage.
- **Cons:** delivery is at least once, so side-effecting consumers need
  idempotency; adds operational work and eventual consistency.

### Synchronous HTTP between services

- **Pros:** explicit request contracts and independent deployability.
- **Cons:** extra network failure paths and deployments; does not provide an
  atomic wallet/payment transaction across services.

## Decision

Keep synchronous calls for current transactional domain operations and use the
outbox for notification and reconciliation completion events. Current imports
and cross-module access are:

- `main` registers the Accounts, Payments, Reconciliation, and shared health
  routers. Accounts router calls its own service/repository.
- Payments service imports Accounts service, exceptions, models, and
  repository functions. It directly reads/locks wallets and calls account
  hold, capture, and release operations. It calls the biller gateway and
  notification service. This direct access to Accounts persistence is known
  coupling debt. Payments router also imports Accounts exception classes.
  The router injects `FakeBillerGateway` by default; the ElectroCo, AquaCo,
  and TopUpNet adapters exist but are not selected by the current payment API
  flow.
- Accounts repository imports the Payments `Payment` model inside transaction
  history lookup to show payment status. This reverse model dependency is
  known debt and makes Accounts history depend on the Payments schema.
- Notifications service imports Accounts `Customer` and Payments `Payment`
  models to build notification recipients and content; it also writes the
  event through `events.outbox`. The events consumer imports notification
  models and service to process requests. Those imports cross module
  ownership; the delivery workflow is currently implemented as shared
  application code, not an independent notification service.
- Reconciliation repository imports the Payments `Payment` model. Its service
  imports Payments service and model to resolve eligible Unknown payments,
  and imports the outbox writer. Matching and automatic resolution remain
  synchronous.
- Events relay uses its own repository/model and shared database session. The
  reconciliation consumer currently logs and acknowledges; it has no
  business-side effect.
- Biller adapters implement the `BillerGateway` abstraction used by Payments.
  Fees has a separate `FeeCalculator` and default config, but Payments
  currently uses its own placeholder `calculate_fee` returning zero; the
  calculator is not wired into the payment flow. This is a known integration
  gap, not a working cross-module call.

## Consequences

This preserves one transaction for current money operations and adds reliable
asynchronous notification delivery and an extension point for reconciliation
events. Model/repository imports create refactoring risk. Future work should
replace cross-module model access with narrow application interfaces or read
models and should test event consumers for duplicate delivery before adding
business side effects. HTTP service calls are deferred until a real deployment
or isolation requirement justifies them.
