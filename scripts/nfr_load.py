"""Locust load profile: 100 users, one payment/second, five per wallet."""

from __future__ import annotations

import csv
import os
import threading
from pathlib import Path

from locust import HttpUser, constant_pacing, task

CUSTOMER_FILE = Path(os.getenv("NFR_CUSTOMERS_FILE", "tmp/nfr-load-customers.csv"))
RUN_ID = os.getenv("NFR_RUN_ID", "")
NFR_BILLER = os.getenv("NFR_BILLER", "AquaCo")
SUBSCRIBERS = {"AquaCo": "10002", "ElectroCo": "1001"}
_customer_ids: list[int] = []
_next_block = 0
_block_lock = threading.Lock()

with CUSTOMER_FILE.open(newline="", encoding="utf-8") as customer_stream:
    _customer_ids = [
        int(row["customer_id"]) for row in csv.DictReader(customer_stream)
    ]

if not RUN_ID:
    raise RuntimeError("Set NFR_RUN_ID to the run_id printed by prepare-load")
if NFR_BILLER not in SUBSCRIBERS:
    raise RuntimeError("NFR_BILLER must be AquaCo or ElectroCo")
if len(_customer_ids) < 1200 or len(_customer_ids) % 12:
    raise RuntimeError("Prepare at least 1200 customers in groups of 12")


class PayLinkPaymentUser(HttpUser):
    wait_time = constant_pacing(1.0)

    def on_start(self) -> None:
        global _next_block
        with _block_lock:
            start = _next_block
            _next_block += 12
        self.customer_ids = _customer_ids[start:start + 12]
        self.request_number = 0
        if len(self.customer_ids) != 12:
            self.stop()

    @task
    def pay_aquaco(self) -> None:
        if self.request_number >= 60:
            self.stop()
            return

        wallet_index = self.request_number // 5
        wallet_attempt = self.request_number % 5
        customer_id = self.customer_ids[wallet_index]
        key = (
            f"nfr-load-{RUN_ID}-{customer_id}-{wallet_attempt}"
        )
        self.request_number += 1
        with self.client.post(
            "/payments",
            name=f"POST /payments {NFR_BILLER}",
            headers={"Idempotency-Key": key},
            json={
                "customer_id": customer_id,
                "biller": NFR_BILLER,
                "subscriber_number": SUBSCRIBERS[NFR_BILLER],
                "bill_amount": "1.00",
            },
            catch_response=True,
        ) as response:
            if response.status_code != 201:
                response.failure(f"HTTP {response.status_code}: {response.text}")
                return
            try:
                result = response.json()
            except ValueError:
                response.failure("response was not JSON")
                return
            if result.get("status") != "Completed":
                response.failure(f"payment state was {result.get('status')}")
