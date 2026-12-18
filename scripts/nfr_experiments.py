"""Run API-level PayLink NFR checks against a live Compose stack."""

from __future__ import annotations

import argparse
import csv
import json
import os
import statistics
import time
import uuid
from concurrent.futures import ThreadPoolExecutor, as_completed
from decimal import Decimal
from pathlib import Path
from typing import Any

import requests
from sqlalchemy import bindparam, create_engine, text

BASE_URL = os.getenv("NFR_BASE_URL", "http://localhost:8000")
DATABASE_URL = os.getenv(
    "NFR_DATABASE_URL",
    "postgresql+psycopg://paylink:paylink_dev@localhost:5532/paylink",
)
TIMEOUT_SECONDS = 45


def request_json(method: str, path: str, **kwargs: Any) -> tuple[int, Any, float]:
    started = time.perf_counter()
    response = requests.request(
        method,
        f"{BASE_URL}{path}",
        timeout=TIMEOUT_SECONDS,
        **kwargs,
    )
    elapsed_ms = (time.perf_counter() - started) * 1000
    try:
        body = response.json()
    except ValueError:
        body = response.text
    return response.status_code, body, elapsed_ms


def register_customer(sequence: int) -> int:
    digits = uuid.uuid4().int % 100_000_000
    body = {
        "full_name": f"PayLink NFR {sequence}",
        "mobile_number": f"010{digits:08d}",
        "national_id": f"9{uuid.uuid4().int % 10_000_000_000_000:013d}",
    }
    status, result, _ = request_json("POST", "/accounts/register", json=body)
    if status != 201:
        raise RuntimeError(f"customer registration failed ({status}): {result}")
    return int(result["id"])


def fund_customer(customer_id: int, amount: Decimal) -> None:
    status, result, _ = request_json(
        "POST",
        f"/accounts/{customer_id}/top-up",
        json={"amount": f"{amount:.2f}", "channel": "simulated_card"},
    )
    if status != 201:
        raise RuntimeError(f"wallet top-up failed ({status}): {result}")


def create_funded_customer(sequence: int, amount: Decimal) -> int:
    customer_id = register_customer(sequence)
    fund_customer(customer_id, amount)
    return customer_id


def payment_request(
    customer_id: int,
    biller: str,
    subscriber_number: str,
    amount: Decimal,
    key: str,
) -> dict[str, Any]:
    status, body, elapsed_ms = request_json(
        "POST",
        "/payments",
        headers={"Idempotency-Key": key},
        json={
            "customer_id": customer_id,
            "biller": biller,
            "subscriber_number": subscriber_number,
            "bill_amount": f"{amount:.2f}",
        },
    )
    payment_id = body.get("id") if isinstance(body, dict) else None
    return {
        "http_status": status,
        "body": body,
        "payment_id": payment_id,
        "elapsed_ms": round(elapsed_ms, 2),
    }


def db_rows(sql: str, params: dict[str, Any] | None = None) -> list[dict[str, Any]]:
    engine = create_engine(DATABASE_URL, pool_pre_ping=True)
    try:
        with engine.connect() as connection:
            statement = text(sql)
            if params and "ids" in params:
                statement = statement.bindparams(bindparam("ids", expanding=True))
            result = connection.execute(statement, params or {})
            return [dict(row._mapping) for row in result]
    finally:
        engine.dispose()


def idempotency_check() -> dict[str, Any]:
    run_id = uuid.uuid4().hex[:12]
    customer_id = create_funded_customer(1, Decimal("1000.00"))
    key = f"nfr-idem-{run_id}"
    payload = {
        "customer_id": customer_id,
        "biller": "AquaCo",
        "subscriber_number": "10002",
        "bill_amount": "10.00",
    }

    started = time.perf_counter()
    results: list[dict[str, Any]] = []
    with ThreadPoolExecutor(max_workers=50) as pool:
        futures = [
            pool.submit(
                request_json,
                "POST",
                "/payments",
                headers={"Idempotency-Key": key},
                json=payload,
            )
            for _ in range(50)
        ]
        for future in as_completed(futures):
            status, body, elapsed = future.result()
            results.append({"http_status": status, "body": body,
                            "elapsed_ms": round(elapsed, 2)})

    response_payment_ids = sorted({
        row["body"]["id"]
        for row in results
        if isinstance(row.get("body"), dict) and row["body"].get("id") is not None
    })
    mapping = db_rows(
        "SELECT payment_id FROM idempotency_keys "
        "WHERE customer_id=:customer_id AND key_value=:key",
        {"customer_id": customer_id, "key": key},
    )
    payment_rows = db_rows(
        "SELECT id FROM payments WHERE customer_id=:customer_id ORDER BY id",
        {"customer_id": customer_id},
    )
    payment_id = mapping[0]["payment_id"] if len(mapping) == 1 else None
    ledger_rows = []
    if payment_id is not None:
        ledger_rows = db_rows(
            "SELECT le.id, le.entry_type, le.amount "
            "FROM ledger_entries le JOIN payments p ON p.hold_id=le.hold_id "
            "WHERE p.id=:payment_id AND le.entry_type='DEBIT'",
            {"payment_id": payment_id},
        )
    return {
        "scenario": "50 identical idempotent requests",
        "run_id": run_id,
        "customer_id": customer_id,
        "key": key,
        "requests": len(results),
        "http_status_counts": {
            str(code): sum(row["http_status"] == code for row in results)
            for code in sorted({row["http_status"] for row in results})
        },
        "unique_response_payment_ids": response_payment_ids,
        "elapsed_seconds": round(time.perf_counter() - started, 2),
        "latency_ms_p50": round(statistics.median(
            row["elapsed_ms"] for row in results
        ), 2),
        "idempotency_key_rows": len(mapping),
        "payment_rows": len(payment_rows),
        "payment_id": payment_id,
        "debit_ledger_rows": len(ledger_rows),
        "debit_amounts": [str(row["amount"]) for row in ledger_rows],
        "checks": {
            "exactly_one_payment": len(payment_rows) == 1,
            "all_successful_responses_share_one_payment": (
                len(response_payment_ids) == 1 and
                all(row["http_status"] == 201 for row in results)
            ),
            "exactly_one_debit": len(ledger_rows) == 1,
        },
    }


def set_mock_mode(mock: str, mode: str) -> None:
    response = requests.post(
        f"http://localhost:{mock}/control",
        json={"mode": mode, "delay": 0},
        timeout=10,
    )
    response.raise_for_status()


def wait_for_topupnet(payment_ids: list[int], deadline_seconds: int = 35) -> None:
    deadline = time.monotonic() + deadline_seconds
    pending = set(payment_ids)
    while pending and time.monotonic() < deadline:
        for payment_id in tuple(pending):
            status, body, _ = request_json("GET", f"/payments/{payment_id}")
            if status == 200 and body.get("status") != "Unknown":
                pending.remove(payment_id)
        if pending:
            time.sleep(0.5)


def outage_check() -> dict[str, Any]:
    run_id = uuid.uuid4().hex[:12]
    customers = [
        create_funded_customer(i + 1, Decimal("100.00")) for i in range(21)
    ]
    groups = {
        "AquaCo": [(customers[i], j) for i in range(10) for j in range(5)],
        "TopUpNet": [(customers[i], j) for i in range(10, 20) for j in range(5)],
        "ElectroCo": [(customers[20], j) for j in range(5)],
    }
    jobs = []
    for biller, entries in groups.items():
        for customer_id, sequence in entries:
            jobs.append((biller, customer_id, sequence))

    set_mock_mode("9001", "silent")
    started = time.perf_counter()
    results: dict[str, list[dict[str, Any]]] = {key: [] for key in groups}
    try:
        with ThreadPoolExecutor(max_workers=105) as pool:
            future_data = {
                pool.submit(
                    payment_request,
                    customer_id,
                    biller,
                    "10001" if biller == "ElectroCo" else "10002",
                    Decimal("10.00"),
                    f"nfr-outage-{run_id}-{biller}-{customer_id}-{sequence}",
                ): (biller, customer_id, sequence)
                for biller, customer_id, sequence in jobs
            }
            for future in as_completed(future_data):
                biller, customer_id, sequence = future_data[future]
                try:
                    result = future.result()
                except requests.RequestException as exc:
                    result = {"exception": repr(exc), "payment_id": None}
                result.update({"customer_id": customer_id, "sequence": sequence})
                results[biller].append(result)
    finally:
        set_mock_mode("9001", "ok")

    topup_ids = [
        int(item["payment_id"])
        for item in results["TopUpNet"]
        if item.get("payment_id") is not None
    ]
    wait_for_topupnet(topup_ids)
    ids = [
        int(item["payment_id"])
        for group in results.values()
        for item in group
        if item.get("payment_id") is not None
    ]
    final_states = db_rows(
        "SELECT biller, status, COUNT(*) AS payment_count, "
        "COALESCE(SUM(total_amount), 0) AS total_amount FROM payments "
        "WHERE id IN :ids GROUP BY biller, status ORDER BY biller, status",
        {"ids": ids},
    ) if ids else []
    summaries = {}
    for biller, rows in results.items():
        latencies = sorted(
            item["elapsed_ms"] for item in rows if "elapsed_ms" in item
        )
        p95_index = max(0, int(len(latencies) * 0.95) - 1)
        summaries[biller] = {
            "requests": len(rows),
            "http_status_counts": {
                str(code): sum(item.get("http_status") == code for item in rows)
                for code in sorted({item.get("http_status") for item in rows
                                    if item.get("http_status") is not None})
            },
            "exceptions": [item["exception"] for item in rows
                           if item.get("exception")],
            "latency_ms_p50": round(statistics.median(latencies), 2)
            if latencies else None,
            "latency_ms_p95": round(latencies[p95_index], 2)
            if latencies else None,
            "latency_ms_max": round(max(latencies), 2) if latencies else None,
        }
    return {
        "scenario": "biller outage mix: 50 AquaCo, 50 TopUpNet, 5 ElectroCo",
        "run_id": run_id,
        "elapsed_seconds": round(time.perf_counter() - started, 2),
        "per_biller_summary": summaries,
        "final_states": [
            {**row, "payment_count": int(row["payment_count"]),
             "total_amount": str(row["total_amount"])}
            for row in final_states
        ],
    }


def prepare_load(count: int, output: Path) -> dict[str, Any]:
    if count <= 0 or count % 12:
        raise ValueError("load customer count must be a positive multiple of 12")
    output.parent.mkdir(parents=True, exist_ok=True)
    run_id = uuid.uuid4().hex[:12]
    with ThreadPoolExecutor(max_workers=30) as pool:
        futures = [
            pool.submit(create_funded_customer, i + 1, Decimal("100.00"))
            for i in range(count)
        ]
        customer_ids = [future.result() for future in as_completed(futures)]
    customer_ids.sort()
    with output.open("w", newline="", encoding="utf-8") as stream:
        writer = csv.writer(stream)
        writer.writerow(["customer_id"])
        writer.writerows((customer_id,) for customer_id in customer_ids)
    return {
        "run_id": run_id,
        "customer_count": len(customer_ids),
        "starting_balance_per_customer": "100.00",
        "starting_total_balance": str(Decimal(count) * Decimal("100.00")),
        "customer_file": str(output),
    }


def audit_check(customer_ids_file: Path | None = None) -> dict[str, Any]:
    tables = db_rows(
        "SELECT table_name FROM information_schema.tables "
        "WHERE table_schema='public' AND table_type='BASE TABLE' "
        "AND table_name ILIKE '%audit%' ORDER BY table_name"
    )
    models = db_rows(
        "SELECT table_name FROM information_schema.tables "
        "WHERE table_schema='public' AND table_type='BASE TABLE' "
        "AND table_name IN ('ledger_entries','agent_ledger_entries') "
        "ORDER BY table_name"
    )
    customer_ids = None
    if customer_ids_file:
        with customer_ids_file.open(newline="", encoding="utf-8") as stream:
            customer_ids = [
                int(row["customer_id"]) for row in csv.DictReader(stream)
            ]
    result = {
        "audit_tables": [row["table_name"] for row in tables],
        "ledger_tables": [row["table_name"] for row in models],
        "customer_count_checked": len(customer_ids) if customer_ids else None,
    }
    if not tables:
        result["result"] = (
            "MISSING: no audit table exists; ledger-to-audit matching cannot be performed"
        )
        return result

    parameters: dict[str, Any] = {}
    if customer_ids is not None:
        parameters["customer_ids"] = customer_ids
    engine = create_engine(DATABASE_URL, pool_pre_ping=True)
    try:
        with engine.connect() as connection:
            ledger_filter = (
                " WHERE wallet_id IN (SELECT id FROM wallets WHERE customer_id IN :customer_ids)"
                if customer_ids is not None else ""
            )
            payment_filter = (
                " WHERE customer_id IN :customer_ids"
                if customer_ids is not None else ""
            )
            query_parameters = dict(parameters)

            def count(sql: str) -> int:
                statement = text(sql)
                if customer_ids is not None:
                    statement = statement.bindparams(
                        bindparam("customer_ids", expanding=True)
                    )
                return int(
                    connection.execute(statement, query_parameters).scalar_one()
                )

            counts = {
                "ledger_entries": count(
                    "SELECT COUNT(*) FROM ledger_entries" + ledger_filter
                ),
                "audited_ledger_entries": count(
                    "SELECT COUNT(*) FROM audit_logs WHERE ledger_entry_id IS NOT NULL"
                    + (" AND ledger_entry_id IN (SELECT le.id FROM ledger_entries le "
                       "JOIN wallets w ON w.id=le.wallet_id WHERE w.customer_id IN :customer_ids)"
                       if customer_ids is not None else "")
                ),
                "agent_ledger_entries": count(
                    "SELECT COUNT(*) FROM agent_ledger_entries WHERE payment_id IN "
                    "(SELECT id FROM payments" + payment_filter + ")"
                ),
                "audited_agent_ledger_entries": count(
                    "SELECT COUNT(*) FROM audit_logs WHERE agent_ledger_entry_id IS NOT NULL"
                    + (" AND agent_ledger_entry_id IN (SELECT ale.id FROM agent_ledger_entries ale "
                       "JOIN payments p ON p.id=ale.payment_id WHERE p.customer_id IN :customer_ids)"
                       if customer_ids is not None else "")
                ),
                "holds": count(
                    "SELECT COUNT(*) FROM holds" + ledger_filter
                ),
                "audited_holds": count(
                    "SELECT COUNT(*) FROM audit_logs WHERE hold_created_id IS NOT NULL"
                    + (" AND hold_created_id IN (SELECT h.id FROM holds h "
                       "JOIN wallets w ON w.id=h.wallet_id WHERE w.customer_id IN :customer_ids)"
                       if customer_ids is not None else "")
                ),
            }
    finally:
        engine.dispose()
    result["counts"] = counts
    source_count = sum(
        counts[key] for key in ("ledger_entries", "agent_ledger_entries", "holds")
    )
    audit_count = sum(
        counts[key]
        for key in (
            "audited_ledger_entries",
            "audited_agent_ledger_entries",
            "audited_holds",
        )
    )
    result["source_count"] = source_count
    result["audit_count"] = audit_count
    result["missing_count"] = source_count - audit_count
    result["result"] = "PASS" if source_count == audit_count else "MISMATCH"
    return result


def verify_load(run_id: str, customer_ids_file: Path) -> dict[str, Any]:
    with customer_ids_file.open(newline="", encoding="utf-8") as stream:
        customer_ids = [int(row["customer_id"]) for row in csv.DictReader(stream)]
    prefix = f"nfr-load-{run_id}-%"
    statement = text(
        "WITH selected_wallets AS ("
        " SELECT id FROM wallets WHERE customer_id IN :customer_ids"
        "), movement AS ("
        " SELECT COALESCE(SUM(CASE entry_type "
        " WHEN 'CREDIT' THEN amount WHEN 'RELEASE' THEN amount "
        " WHEN 'DEBIT' THEN -amount ELSE 0 END), 0) AS net "
        " FROM ledger_entries WHERE wallet_id IN (SELECT id FROM selected_wallets)"
        "), held AS ("
        " SELECT COALESCE(SUM(amount), 0) AS amount FROM holds "
        " WHERE wallet_id IN (SELECT id FROM selected_wallets) AND status='ACTIVE'"
        ") SELECT movement.net - held.amount AS available_balance "
        "FROM movement CROSS JOIN held"
    ).bindparams(bindparam("customer_ids", expanding=True))
    engine = create_engine(DATABASE_URL, pool_pre_ping=True)
    try:
        with engine.connect() as connection:
            balance = connection.execute(
                statement, {"customer_ids": customer_ids}
            ).scalar_one()
            payment_rows = connection.execute(
                text(
                    "SELECT p.status, COUNT(*) AS payment_count, "
                    "COALESCE(SUM(p.total_amount), 0) AS total_amount "
                    "FROM idempotency_keys k JOIN payments p ON p.id=k.payment_id "
                    "WHERE k.key_value LIKE :prefix GROUP BY p.status ORDER BY p.status"
                ),
                {"prefix": prefix},
            ).all()
            debit_count = connection.execute(
                text(
                    "SELECT COUNT(*) FROM idempotency_keys k "
                    "JOIN payments p ON p.id=k.payment_id "
                    "JOIN ledger_entries le ON le.hold_id=p.hold_id "
                    "WHERE k.key_value LIKE :prefix AND le.entry_type='DEBIT'"
                ),
                {"prefix": prefix},
            ).scalar_one()
            debit_distribution = connection.execute(
                text(
                    "SELECT COUNT(*) AS payments, "
                    "COUNT(*) FILTER (WHERE debit_count=1) AS exactly_one_debit, "
                    "COUNT(*) FILTER (WHERE debit_count<>1) AS other_debit_count "
                    "FROM (SELECT p.id, COUNT(le.id) AS debit_count "
                    "FROM idempotency_keys k JOIN payments p ON p.id=k.payment_id "
                    "LEFT JOIN ledger_entries le ON le.hold_id=p.hold_id "
                    "AND le.entry_type='DEBIT' WHERE k.key_value LIKE :prefix "
                    "GROUP BY p.id) AS per_payment"
                ),
                {"prefix": prefix},
            ).mappings().one()
            movement_rows = connection.execute(
                text(
                    "SELECT "
                    "COALESCE(SUM(CASE WHEN entry_type='CREDIT' THEN amount ELSE 0 END),0) AS credits, "
                    "COALESCE(SUM(CASE WHEN entry_type='DEBIT' THEN amount ELSE 0 END),0) AS debits, "
                    "COALESCE(SUM(CASE WHEN entry_type='RELEASE' THEN amount ELSE 0 END),0) AS releases "
                    "FROM ledger_entries WHERE wallet_id IN ("
                    "SELECT id FROM wallets WHERE customer_id IN :customer_ids)"
                ).bindparams(bindparam("customer_ids", expanding=True)),
                {"customer_ids": customer_ids},
            ).mappings().one()
            active_holds = connection.execute(
                text(
                    "SELECT COALESCE(SUM(amount),0) FROM holds "
                    "WHERE status='ACTIVE' AND wallet_id IN ("
                    "SELECT id FROM wallets WHERE customer_id IN :customer_ids)"
                ).bindparams(bindparam("customer_ids", expanding=True)),
                {"customer_ids": customer_ids},
            ).scalar_one()
    finally:
        engine.dispose()
    expected_balance = (
        Decimal(str(movement_rows["credits"]))
        + Decimal(str(movement_rows["releases"]))
        - Decimal(str(movement_rows["debits"]))
        - Decimal(str(active_holds))
    )
    seed_balance = Decimal(len(customer_ids)) * Decimal("100.00")
    balance_checks = {
        "at_least_one_payment": debit_distribution["payments"] > 0,
        "credits_match_seed_balance": Decimal(
            str(movement_rows["credits"])
        ) == seed_balance,
        "ledger_formula_matches_available_balance": (
            expected_balance == Decimal(str(balance))
        ),
        "exactly_one_debit_for_each_payment": (
            debit_distribution["payments"]
            == debit_distribution["exactly_one_debit"]
        ),
    }
    return {
        "run_id": run_id,
        "customer_count": len(customer_ids),
        "payments_by_status": [
            {"status": row.status, "count": row.payment_count,
             "total_amount": str(row.total_amount)}
            for row in payment_rows
        ],
        "final_charge_debit_rows": int(debit_count),
        "payments_with_exactly_one_debit": int(
            debit_distribution["exactly_one_debit"]
        ),
        "payments_with_other_debit_count": int(
            debit_distribution["other_debit_count"]
        ),
        "payment_rows": int(debit_distribution["payments"]),
        "ledger_credits": str(movement_rows["credits"]),
        "ledger_debits": str(movement_rows["debits"]),
        "ledger_releases": str(movement_rows["releases"]),
        "active_holds": str(active_holds),
        "seed_balance_expected": str(seed_balance),
        "available_balance_expected_from_ledger": str(expected_balance),
        "aggregate_available_balance": str(balance),
        "balance_checks": balance_checks,
        "result": "PASS" if all(balance_checks.values()) else "FAIL",
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("idempotency")
    sub.add_parser("outage")
    audit = sub.add_parser("audit")
    audit.add_argument("--customers", type=Path)
    prepare = sub.add_parser("prepare-load")
    prepare.add_argument("--count", type=int, default=1200)
    prepare.add_argument("--output", type=Path,
                         default=Path("tmp/nfr-load-customers.csv"))
    verify = sub.add_parser("verify-load")
    verify.add_argument("--run-id", required=True)
    verify.add_argument("--customers", type=Path,
                        default=Path("tmp/nfr-load-customers.csv"))
    args = parser.parse_args()
    if args.command == "idempotency":
        result = idempotency_check()
    elif args.command == "outage":
        result = outage_check()
    elif args.command == "audit":
        result = audit_check(args.customers)
    elif args.command == "prepare-load":
        result = prepare_load(args.count, args.output)
    else:
        result = verify_load(args.run_id, args.customers)
    print(json.dumps(result, indent=2, default=str))


if __name__ == "__main__":
    main()
