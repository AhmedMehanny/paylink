# PayLink NFR Measurement Record

This file records observed measurements only. A scenario remains **Pending** until its command has run against the Compose stack and its actual output has been reviewed.

## Environment

- Branch: `chore/nfr-measurements`, stacked on `fix/compose-demo-stack` and `fix/reconciliation-migration-test` because those commits repair Compose migrations and the migration-head test.
- API: `http://localhost:8000`
- Database: Compose PostgreSQL on `localhost:5532/paylink`
- Load tool: Locust (installed in the repository `.venv`; version to record at run time).
- No live measurements have been run on this branch yet.

## Results

| Measurement | Method and acceptance check | Result |
| --- | --- | --- |
| Idempotency | 50 concurrent identical requests using one key; verify one payment and one linked debit. | **Passed:** all 50 returned HTTP 201 and payment ID 8; one idempotency row, one payment row, one debit of `12.50`. Elapsed `1.45s`; response p50 `648.44ms`. Run `32c5034f4399`. |
| Biller outage | ElectroCo silent; send 50 AquaCo, 50 TopUpNet, and 5 ElectroCo payments. | **Observed:** 105/105 returned HTTP 201, no request exceptions. Final states: AquaCo 50 `COMPLETED` (`625.00` total), TopUpNet 50 `COMPLETED` (`550.00`), ElectroCo 5 `UNKNOWN` (`62.50`). Total elapsed `19.68s`. Run `c99035997363`. Timings below. |
| Audit consistency | Compare source ledger, commission, and hold rows with audit references; verify PostgreSQL append-only trigger. | **Partial:** migration `f914ac2d7b60` is current head and `audit_logs` exists. The database has 2,262 ledger rows and 1,028 holds from before the migration, with zero audit references for those historical rows. A new customer run (`cea4d14abcfd`) had 2 ledger rows + 1 hold and 3 matching audit rows (`PASS`, missing 0). PostgreSQL rejected both a no-op UPDATE and DELETE with `audit_logs are append-only`. |
| Load | Locust, 100 users, 1-second pacing, 60-second run window. | **Target missed:** 813 requests, 0 failures, final aggregate `12.54 req/s`. Average latency `7,670ms`, median `7,400ms`, p95 `10,000ms`, max `22,162ms`. 100 users spawned. All 813 payments completed; each had exactly one debit. Opening funds `120000.00`; closing aggregate available balance `117154.50`, matching `120000.00 - 2845.50` in ledger. Run `9bee35fdc016`. |

### Outage timings

Timings are wall-clock response time per API request during concurrent load; they include contention and application processing.

| Biller | Requests | HTTP results | p50 | p95 | Max | Final states |
| --- | ---: | --- | ---: | ---: | ---: | --- |
| AquaCo | 50 | 50 × 201 | 5,604.80 ms | 7,066.04 ms | 7,921.28 ms | 50 Completed |
| TopUpNet | 50 | 50 × 201 | 7,353.61 ms | 8,237.47 ms | 8,585.48 ms | 50 Completed after callback |
| ElectroCo (silent) | 5 | 5 × 201 | 16,766.36 ms | 17,470.54 ms | 18,068.50 ms | 5 Unknown |

### Load-test ledger calculation

Locust spawned 100 users as configured. The system did not approach the 100 payments/second target: it completed 813 requests with a final measured rate of `12.54 req/s`. The database query found 813 `COMPLETED` payments, 813 final-charge debits, zero payments with a different debit count, `120000.00` in seed credits, `2845.50` in debits, no releases or active holds, and available balance `117154.50`. The script's three balance/debit checks returned true.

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
one second. These facts identify candidates to measure; they do not establish
which candidate caused the baseline throughput.

`scripts/nfr_load.py` now supports the controlled `AquaCo` and `ElectroCo`
profiles through `NFR_BILLER`; the app worker count can be set with
`PAYLINK_UVICORN_WORKERS` and defaults to one. Comparative baseline, ElectroCo,
and multi-worker results remain pending. Record `docker stats --no-stream`, app
and mock logs, request latency, error count, and ledger-derived closing
balances. Do not treat the older run as a zero-delay control unless the mock
control response and run configuration are captured with that run.
