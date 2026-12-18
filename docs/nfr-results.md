# PayLink NFR Measurement Record

This file records observed measurements only. A scenario remains **Pending** until its command has run against the Compose stack and its actual output has been reviewed.

## Environment

- Branch: `chore/load-diagnosis`, stacked on the Compose, reconciliation migration test, NFR measurement, and audit-log branches.
- API: `http://localhost:8000`
- Database: Compose PostgreSQL on `localhost:5532/paylink`
- Load tool: Locust 2.48.0 in the repository `.venv`.
- Controlled variants used `PAYLINK_UVICORN_WORKERS` and `PAYLINK_POSTGRES_MAX_CONNECTIONS`; default settings remain one API worker and 100 PostgreSQL connections.

## Results

| Measurement | Method and acceptance check | Result |
| --- | --- | --- |
| Idempotency | 50 concurrent identical requests using one key; verify one payment and one linked debit. | **Passed:** all 50 returned HTTP 201 and payment ID 8; one idempotency row, one payment row, one debit of `12.50`. Elapsed `1.45s`; response p50 `648.44ms`. Run `32c5034f4399`. |
| Biller outage | ElectroCo silent; send 50 AquaCo, 50 TopUpNet, and 5 ElectroCo payments. | **Observed:** 105/105 returned HTTP 201, no request exceptions. Final states: AquaCo 50 `COMPLETED` (`625.00` total), TopUpNet 50 `COMPLETED` (`550.00`), ElectroCo 5 `UNKNOWN` (`62.50`). Total elapsed `19.68s`. Run `c99035997363`. Timings below. |
| Audit consistency | Compare source ledger, commission, and hold rows with audit references; verify PostgreSQL append-only trigger. | **Partial:** migration `f914ac2d7b60` is current head and `audit_logs` exists. The database has 2,262 ledger rows and 1,028 holds from before the migration, with zero audit references for those historical rows. A new customer run (`cea4d14abcfd`) had 2 ledger rows + 1 hold and 3 matching audit rows (`PASS`, missing 0). PostgreSQL rejected both a no-op UPDATE and DELETE with `audit_logs are append-only`. |
| Load | Locust, 100 users, 1-second pacing, 60-second run window. | **Target missed:** historical run `9bee35fdc016` achieved `12.54 req/s`; the current one-worker controlled baseline achieved `11.28 req/s`; the best valid variant achieved `41.87 req/s` at 8 workers and 200 PostgreSQL connections. Full comparison and balances are below. |

### Outage timings

Timings are wall-clock response time per API request during concurrent load; they include contention and application processing.

| Biller | Requests | HTTP results | p50 | p95 | Max | Final states |
| --- | ---: | --- | ---: | ---: | ---: | --- |
| AquaCo | 50 | 50 × 201 | 5,604.80 ms | 7,066.04 ms | 7,921.28 ms | 50 Completed |
| TopUpNet | 50 | 50 × 201 | 7,353.61 ms | 8,237.47 ms | 8,585.48 ms | 50 Completed after callback |
| ElectroCo (silent) | 5 | 5 × 201 | 16,766.36 ms | 17,470.54 ms | 18,068.50 ms | 5 Unknown |

### Load-test ledger calculation

Locust spawned 100 users as configured. The system did not approach the 100 payments/second target: it completed 813 requests with a final measured rate of `12.54 req/s`. The database query found 813 `COMPLETED` payments, 813 final-charge debits, zero payments with a different debit count, `120000.00` in seed credits, `2845.50` in debits, no releases or active holds, and available balance `117154.50`. The script's three balance/debit checks returned true.

### Controlled load diagnosis results

Each run used the same prepared set of 1,200 funded customers, 100 Locust users,
one-second pacing, and a 60-second window. AquaCo's mock control was set to
`mode=ok, delay=0` for the controlled variants. The baseline started from the
newly started mock whose source default delay is zero.

| Variant | Load result | Latency (avg / p50 / p95 / max) | Errors | DB/balance evidence |
| --- | --- | --- | ---: | --- |
| 1 worker, Postgres default 100 connections | 737 requests; `11.28 req/s` (`23a3343ec993`) | `8,492 / 8,500 / 12,000 / 15,009 ms` | 0 | 737 Completed, one debit each; available `117,420.50`; all checks PASS. |
| 4 workers, Postgres default 100 connections | 1,588 requests; `25.63 req/s` (`23a3343ec993-workers4`) | `3,832 / 3,600 / 6,400 / 11,608 ms` | 0 | 1,588 Completed, one debit each; available `111,862.50`; all checks PASS. |
| 8 workers, Postgres default 100 connections | 1,631 requests; `27.59 req/s` (`23a3343ec993-workers8`) | `3,553 / 3,400 / 5,900 / 9,479 ms` | 52: 41 HTTP 500, 11 HTTP 0 | 1,582 Completed, each with one debit; available `106,325.50`. Ledger checks PASS for persisted payments, but Locust run FAILED. PostgreSQL logs report `sorry, too many clients already`. |
| 8 workers, Postgres `max_connections=200` | 2,569 requests; `41.87 req/s` (`23a3343ec993-workers8-db200`) | `2,355 / 2,200 / 3,800 / 6,024 ms` | 0 | 2,569 Completed, one debit each; available `97,334.00`; all checks PASS. |
| ElectroCo-only profile (invalid input) | 6,000 requests; `101.37 req/s` (`23a3343ec993-electroco`) | `169 / 150 / 350 / 470 ms` | 6,000 HTTP 422 | No payment rows; verifier returns `FAIL`. This is validation throughput, not payment throughput. |

During the 8-worker/100-connection run, one `docker stats --no-stream` sample
showed app `589.10% CPU / 691.9 MiB`, Postgres `194.64% / 356.2 MiB`. The 4-worker
sample showed app `524.67% / 383.9 MiB` and Postgres `130.43% / 239.5 MiB`.
These are point-in-time observations.

Worker concurrency materially improved throughput. The default 100-connection
limit caused real request failures at 8 workers; raising it to 200 removed those
failures and increased the measured rate to `41.87 req/s`. That is the best
valid run, still below 100/s. The remaining limit was not isolated to one
specific query or CPU stage; further profiling and database/application
optimization would be needed before claiming a path to 100/s.

The ElectroCo experiment exposed a separate integration mismatch: the load
profile's meter `1001` is four characters, while `PaymentCreate.subscriber_number`
requires at least five and the ElectroCo mock contains only four-character
meter keys. All 6,000 requests failed validation; do not count this run as
successful load.

## Commands

Start the stack in one PowerShell window from the repository root:

```powershell
docker compose up --build -d
docker compose ps
curl.exe -i http://localhost:8000/health
```

Only proceed when the application health response is HTTP 200 with `{"status":"up","database":"up"}` and the database, broker, and three biller mocks report healthy.

Run the idempotency and outage exercises, and record the audit gap:

```powershell
.\.venv\Scripts\python.exe scripts\nfr_experiments.py idempotency
.\.venv\Scripts\python.exe scripts\nfr_experiments.py outage
.\.venv\Scripts\python.exe scripts\nfr_experiments.py audit
```

Prepare load accounts and copy the printed `run_id`:

```powershell
.\.venv\Scripts\python.exe scripts\nfr_experiments.py prepare-load --count 1200 --output tmp\nfr-load-customers.csv
$env:NFR_RUN_ID = '<run_id printed by prepare-load>'
$env:NFR_CUSTOMERS_FILE = 'tmp\nfr-load-customers.csv'
```

Run 100 users with a one-second pacing interval for 60 seconds, then verify the loaded customers' ledger-derived aggregate available balance:

```powershell
.\.venv\Scripts\locust.exe -f scripts\nfr_load.py --headless -H http://localhost:8000 -u 100 -r 100 -t 60s --stop-timeout 30 --csv tmp\nfr-load --csv-full-history
.\.venv\Scripts\python.exe scripts\nfr_experiments.py verify-load --run-id $env:NFR_RUN_ID --customers $env:NFR_CUSTOMERS_FILE
```

Locust's actual achieved rate may be below 100 requests/second if the API or host cannot sustain it; report the observed rate and all failures without converting the target into a claimed result.

After measurements, stop containers but preserve the local DB volume:

```powershell
docker compose down
```

Do not use `-v`.

## Audit log implementation and live verification

The audit module adds SQLAlchemy insert listeners for `LedgerEntry`,
`AgentLedgerEntry`, and `Hold`. The listener inserts its audit row through the
same database connection and transaction as the movement. Reconciliation
reviews are appended in the review transaction. PostgreSQL migrations install
a trigger that rejects `UPDATE` and `DELETE`; ORM listeners reject those
operations in SQLite tests. Request actor identifiers are currently supplied
by request data or inferred from the payment/customer, because this API has no
authentication or authorization.

`tests/test_audit.py` checks a ledger entry's audit row, update/delete refusal,
rollback atomicity, and ledger-to-audit counts scoped to one customer. The
`scripts/nfr_experiments.py audit` mode compares ledger, agent-ledger, and hold
row counts against their audit references. Historical movements created before
this migration are not backfilled and will be reported as missing by an
unscoped check.

**Compose verification:** The user-provided `docker compose up --build -d`
output shows all eight services started, all healthchecked services healthy,
the `migrate` service exited successfully, and the app healthy. `alembic current`
reported `f914ac2d7b60 (head)`. Unscoped audit comparison returned 2,262
ledger entries, 1,028 holds, zero audit rows, and `MISMATCH`; these are
pre-migration movements and are not backfilled. The scoped fresh-customer check
returned 2 ledger entries + 1 hold and 3 corresponding audit records with
`missing_count: 0` and `result: PASS`. Direct PostgreSQL UPDATE and DELETE
attempts both returned exit code 1 and `ERROR: audit_logs are append-only`.

## Load diagnosis

The recorded baseline used the AquaCo profile and achieved `12.54 req/s` with
zero Locust failures. The current configuration evidence shows one Uvicorn
worker by default in the app's Compose command (`PAYLINK_UVICORN_WORKERS`),
the synchronous `/payments` FastAPI handler and
synchronous `httpx.Client` biller adapter, SQLAlchemy's default connection pool
configuration in `src/shared/database.py`, and an AquaCo mock delay default of
zero in `mock_billers/common.py`. TopUpNet's separate callback delay defaults to
one second. The API handler calls a synchronous biller gateway before returning;
one Uvicorn worker materially limited this workload. Eight workers also exceeded
PostgreSQL's default connection cap in the controlled run.

`scripts/nfr_load.py` now supports the `AquaCo` profile through `NFR_BILLER`; an
ElectroCo-only attempt was rejected at request validation because the profile's
meter `1001` is shorter than `PaymentCreate.subscriber_number`'s five-character
minimum, and the existing ElectroCo mock uses only four-character meter keys.
The run returned HTTP 422 for all 6,000 requests and created no payments, so its
apparent `101.37 req/s` is an invalid-request rate, not throughput. The load
balance verifier now requires at least one payment to prevent vacuous success.
The app worker count can be set with `PAYLINK_UVICORN_WORKERS` and defaults to
one. Compose also allows Postgres `max_connections` to be varied with
`PAYLINK_POSTGRES_MAX_CONNECTIONS`, defaulting to 100. The best observed result
was 8 workers with 200 connections at `41.87 req/s`, zero errors, p95 `3,800 ms`,
and ledger checks passing. The 100/s target remains unmet. With 8 workers and
the default 100 connections, server logs showed `sorry, too many clients
already`; with 200, Locust reported zero failures. These results identify the
worker count and connection cap as measured constraints; the remaining CPU and
database workload was not isolated to a specific query or code path.
