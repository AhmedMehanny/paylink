# Architecture quality: measured status and current evidence

PayLink is a layered modular monolith. FastAPI routes invoke application services in one Python repository and share PostgreSQL. Docker Compose runs the API, database, RabbitMQ, three biller mocks, a migration job, an event relay, a reconciliation consumer, and a notification worker. The modules express boundaries, but the database and process are shared; they are not independently deployable services.

## Evidence against the quality goals

| Goal | Target | Observed evidence | Assessment |
| --- | --- | --- | --- |
| Money correctness and idempotency | No duplicate debit; no negative balance | 50 concurrent identical requests returned 50 × HTTP 201 for one payment ID, with one idempotency row and one debit of EGP 12.50. The controlled valid load run at 8 API workers / 200 DB connections completed 2,569 payments with one debit each and all balance checks passing. | Demonstrated for measured scenarios; not a proof for every failure mode. |
| Performance | 100 payments/s for 60 s, zero 5xx | Best valid run: 41.87 requests/s, 0 Locust errors, p95 3,800 ms. One-worker baseline: 11.28 requests/s. | Target not met. |
| Biller resilience | Other billers continue during one outage; timed-out biller becomes Unknown after 10 s | During a silent ElectroCo run, 50 AquaCo and 50 TopUpNet requests completed; 5 ElectroCo requests became Unknown. Their measured p50/p95 were 16,766/17,470 ms under contention. | Isolation observed; response-time target is not demonstrated and observed latency exceeded 10 s. |
| Modifiability | ElectroCo v2 change touches zero files in Accounts, Payments, Fees, Notifications | The v2 REST/JSON adapter implements `BillerGateway`, signs requests with HMAC-SHA256, and is selected through the biller registry. Payments calls the registry and fee calculator. No change-set measurement for the zero-file criterion is recorded. | Extension points exist; acceptance criterion remains unverified. |
| Auditability | Every money movement has actor, time, and reason | Fresh scoped run: 2 ledger entries + 1 hold matched 3 audit rows; PostgreSQL rejected UPDATE and DELETE. The pre-migration database had 2,262 ledger entries and 1,028 holds without audit references. | New movements verified; historical coverage is incomplete. Actor identity is not authenticated by the current API. |
| Testability | At least 70% domain line coverage and hard-case coverage | CI workflow requires 70% total source coverage. Recent prompt-log entry reports 183 passed, 1 skipped, 81.20% coverage; hosted Actions status was unavailable during this review. | Recorded local result clears the threshold; hosted status and full hard-case mapping need confirmation. |

Load diagnosis showed a material connection-capacity issue: 8 workers with PostgreSQL `max_connections=100` produced 52 failures (41 HTTP 500, 11 connection failures) and PostgreSQL logged `too many clients already`. At 200 connections, the run had zero errors and higher throughput. The 6,000-request ElectroCo-only run is excluded from performance results because all requests used a four-character meter number, were rejected with HTTP 422, and created no payments.

## Quality implications

The synchronous biller request remains on the payment initiation path. This keeps the outcome simple to reason about, but puts external latency and availability in the API request budget. Notification delivery is persisted and handled by a worker; RabbitMQ outbox events are also present. Reconciliation upload, matching, and Unknown resolution still run synchronously in the API transaction, so its consumer does not make that work asynchronous.

The service interfaces and adapter registry support adding a biller without rewriting payment orchestration. Fee rules use a factory and fixed, percentage, and tiered strategies. These are real extension points, while shared SQLAlchemy models and direct cross-module repository imports still couple modules. A future change should preserve those interfaces and add a diff-based check for the ElectroCo v2 zero-file acceptance criterion.

## Next actions

1. Profile database and synchronous request-path cost before claiming the 100/s target; repeat load with valid biller inputs and verify ledger invariants.
2. Measure outage isolation and the 10-second Unknown behavior without load contention, then separately report request latency under load.
3. Add a reproducible change report for ElectroCo v2 that lists modified paths and proves the protected module count is zero.
4. Decide whether to backfill audit metadata for legacy movements; actor attribution cannot be reconstructed reliably without historical source data.
5. Confirm current hosted CI and map the hard-case requirements to named tests.

## Sources

Measurements are transcribed from [NFR results](nfr-results.md) and the load diagnosis in [Compose demo evidence](compose-demo-evidence.md). Implementation references: `src/billers/electroco.py`, `src/billers/registry.py`, `src/payments/service.py`, `src/fees/rules.py`, `src/fees/calculator.py`, `.github/workflows/ci.yml`, and `docs/prompt-log.md`.
