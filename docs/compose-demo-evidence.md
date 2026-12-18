# Compose Demo Stack Evidence

Date: 2026-12-18  
Branch: `fix/compose-demo-stack`  
Base: `origin/main` at `79e4ad9989273a8dd9195e53dc9ff03e70541c57`

## Startup issue and migration repair

The first `docker compose up --build -d` stopped because Alembic reported multiple heads. The conflicting revisions were `d1a7c9e4f602` (agent commission) and `c7e4b1d2a903` (transactional outbox); both follow `b06f8e3b4a3f`. A no-op merge revision, `8ee290d73288`, now has both revisions as parents. This resolves the migration graph without changing either feature migration.

After the merge revision was added, `docker compose up --build -d` completed. The migration log showed both feature revisions applied and then:

```text
Running upgrade c7e4b1d2a903, d1a7c9e4f602 -> 8ee290d73288, merge agent commission and outbox heads
```

The database reported `8ee290d73288` as its current Alembic version, and `alembic heads` reported only `8ee290d73288 (head)`.

## Compose health

The live `docker compose ps` check showed the following services running: `app` (healthy), `db` (healthy), `rabbitmq` (healthy), `electroco-mock` (healthy), `aquaco-mock` (healthy), `topupnet-mock` (healthy), `event-relay`, `reconciliation-consumer`, and `notification-worker`. The one-shot `migrate` service completed with exit code 0 in the startup output.

The real health request returned:

```text
HTTP/1.1 200 OK
{"status":"up","database":"up"}
```

The migrated database had 17 base tables: 16 application tables and `alembic_version`.

## API-to-mock biller exercise

The following results came from requests through the application API while the Compose biller mocks were running. Values use synthetic demo accounts and subscriber numbers.

| Scenario | Observed result |
| --- | --- |
| Wallet funding | Simulated card top-up of `5000.00`, HTTP 201. |
| ElectroCo success | API payment completed for bill amount `350.00`, fee `2.50`, total `352.50`. |
| AquaCo refusal | Mock set to refuse; payment moved through `SentToBiller -> Failed -> Refunded` with error `A500`. |
| ElectroCo timeout | Silent mock exceeded the adapter timeout; API returned `Unknown` for bill `25.00`, total `27.50`; a `27.50` hold remained active pending reconciliation. |
| TopUpNet callback | Duplicate-callback mode returned an initially `Unknown` payment, followed by two callback requests logged by the application, each HTTP 200. The payment reached `Completed` once. |

The database rows from the exercise show payment 1 (`ElectroCo`, `350.00`, `COMPLETED`), payment 2 (`AquaCo`, `100.00`, `REFUNDED`), payment 3 (`ElectroCo`, `25.00`, `UNKNOWN`), and payment 4 (`TopUpNet`, `100.00`, `COMPLETED`). Payment 4 has one `UNKNOWN -> COMPLETED` event despite the two callback requests. Its hold is `CAPTURED` and there is one matching `DEBIT` ledger entry of `101.50`. Payment 3's hold remains `ACTIVE` for `27.50`.

One initial request used a four-character subscriber number and was rejected by request validation with HTTP 422 (`string_too_short`, minimum length 5). The successful scenarios were rerun with valid five-character subscriber numbers; the validation failure was not counted as a biller integration failure.

The application log showed two `POST /payments/topupnet/callback` requests with HTTP 200. The mock's in-memory callback counter was queried from a separate Python process and returned an empty list, so that counter is not evidence of the callback count; the application log and payment event/ledger state are the evidence used above.

## Reproduction and cleanup

From the repository root, with Docker Desktop running:

```powershell
docker compose up --build -d
docker compose ps
curl.exe -i http://localhost:8000/health
docker compose logs migrate
docker compose exec -T db psql -U paylink -d paylink -c "SELECT version_num FROM alembic_version;"
```

For API scenarios, fund a synthetic customer's wallet through the wallet top-up API, then create payments through the payment API using the biller and subscriber fields. Set mock controls through each mock's control endpoint before the refusal, timeout, and duplicate-callback scenarios. Inspect the payment event endpoint, application callback logs, `payment_events`, `holds`, and `ledger_entries` to verify final state and ledger effects. Reset mock controls to normal after the scenarios.

Stop the stack after verification with `docker compose down`. Do not add `-v`; the named database volume contains local development data.

## Evidence provenance and limits

The startup failure, initial migration output, corrected full end-to-end API responses, and callback request log lines above were captured in the working session before this note was written. The current service health, health endpoint, migration version, application table list, and payment/hold/ledger/event rows were queried again directly from the running Compose stack. This is local integration evidence; it is not a hosted CI result.

The full local test command `\.venv\Scripts\python.exe -m pytest -q --cov=src --cov-report=term-missing --cov-fail-under=70` completed with `177 passed, 1 failed, 1 skipped`; total coverage was `80.61%`. The failure is `tests/test_reconciliation.py::test_reconciliation_migration_is_single_head_after_notifications`, which asserts the single head's `down_revision` is the old scalar `b06f8e3b4a3f`. The valid merge head instead has both `c7e4b1d2a903` and `d1a7c9e4f602` as parents. This stale assertion needs a separate test-fix branch; it was not changed here.
