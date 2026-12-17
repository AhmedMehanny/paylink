# Architecture quality: performance, availability, and modifiability

PayLink favors money correctness. PostgreSQL row locks serialize wallet hold
creation; unique idempotency keys and payment transitions protect repeated
requests. Ledger entries and active holds derive available and held balances.
The concurrency test exists, but the NFR-1 50-repeat idempotency run and full
final-charge audit are pending; the concurrency test does not measure throughput.

Performance is **not measured yet**. Payment initiation calls the biller
adapter synchronously; settlement parsing, matching, and Unknown resolution
also run in the upload transaction. The notification worker and outbox relay
move delivery from the request path, but polling intervals and the single API
and database remain limits. Run the NFR-2 k6/Locust test at 100 payments/s for
60 seconds; record 5xx, latency, and post-run balance/ledger invariants.

Availability tactics are PostgreSQL health checks, persisted payment and
notification state, an outbox that retains events during RabbitMQ outages, and
notification polling fallback. The local stack has one PostgreSQL instance
and one API container, with no failover or API replication. Adapter unit tests
do not prove NFR-3 isolation. Its pending outage test stops ElectroCo, sends 50
AquaCo, 50 TopUpNet, and 5 ElectroCo payments, then checks states and timings.

Modifiability tactics include the `BillerGateway` interface and three adapters,
module folders, fee-rule strategies, and an outbox. The payment API currently
injects `FakeBillerGateway`; the three biller adapters are not wired into that
flow. Payments also does not use Fees `FeeCalculator`; its `calculate_fee`
placeholder returns zero. Adding a biller is not validated against NFR-4's
ElectroCo v2 change test. Direct cross-module model/repository access is known
debt ([ADR 0002](adr/0002-module-communication.md)).

| NFR | Target | How we will measure | Status today |
| --- | --- | --- | --- |
| NFR-1 Correctness | Zero duplicate charges/negative balances; one final charge per payment | Concurrent wallet, 50 repeated idempotency requests, duplicate callback tests; inspect balances and ledger | Concurrency test exists; 50-repeat and complete ledger check pending |
| NFR-2 Performance | 100 payments/s for 60 s, 0 HTTP 5xx | k6/Locust report plus post-run wallet and ledger checks | Not measured yet; load test pending |
| NFR-3 Resilience | Other billers continue during one outage; failed biller reaches Unknown after 10 s | Outage integration test from requirements | Not measured yet; outage test pending |
| NFR-4 Modifiability | ElectroCo v2 changes 0 Accounts, Payments, Fees, Notifications files | Attach `git diff --name-only` to change report | Not verified; ElectroCo v2 change pending |
| NFR-5 Auditability | 100% of money movements have who/when/why audit records | Compare 100 ledger movements to audit records | Not met by current models; audit record model and test absent |
| NFR-6 Testability | >=70% domain line coverage and tests for HC-1 through HC-8 | CI coverage artifact and named hard-case test list | Latest B4 run: 77.68%; full HC mapping unverified |

Targets and measurement procedures are from `docs/requirements.md`. The 77.68%
figure is the B4 local full-suite result, not a load or availability measurement.
