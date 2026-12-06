"""ElectroCo adapter: REST/JSON, synchronous.

Implements the BillerGateway contract and hides everything ElectroCo specific
(URLs, field names, error format). The rest of the system only sees
BillerResult / BillerTimeoutError.
"""
import os
from decimal import Decimal

import httpx

from .gateway import (
    BillerGateway,
    BillerResult,
    BillerStatus,
    BillerTimeoutError,
)

DEFAULT_BASE_URL = "http://localhost:9001"
DEFAULT_TIMEOUT_SECONDS = 10.0


class ElectroCoGateway(BillerGateway):
    def __init__(
        self,
        base_url: str = DEFAULT_BASE_URL,
        timeout: float = DEFAULT_TIMEOUT_SECONDS,
        client: httpx.Client | None = None,
    ):
        self._client = client or httpx.Client(base_url=base_url, timeout=timeout)

    @classmethod
    def from_env(cls) -> "ElectroCoGateway":
        return cls(
            base_url=os.getenv("ELECTROCO_BASE_URL", DEFAULT_BASE_URL),
            timeout=float(os.getenv("BILLER_TIMEOUT_SECONDS", DEFAULT_TIMEOUT_SECONDS)),
        )

    def send(
        self, external_reference: str, subscriber_number: str, amount: Decimal
    ) -> BillerResult:
        payload = {
            "reference": external_reference,
            "meter_number": subscriber_number,
            "amount": str(amount),  # exact decimal, never float
        }
        response = self._request("POST", "/payments", json=payload)
        if response.status_code == 200:
            return BillerResult(BillerStatus.SUCCESS)
        if 400 <= response.status_code < 500:
            return BillerResult(
                BillerStatus.FAILED,
                error_code=self._error_code(response),
                message="ElectroCo refused the payment",
            )
        # 5xx: we do not know if ElectroCo processed it -> never a hard failure
        return BillerResult(BillerStatus.PENDING, message="ElectroCo server error")

    def get_status(self, external_reference: str) -> BillerResult:
        response = self._request("GET", f"/payments/{external_reference}")
        if response.status_code == 200:
            return BillerResult(BillerStatus.SUCCESS)
        if response.status_code == 404:
            return BillerResult(BillerStatus.NOT_FOUND)
        return BillerResult(BillerStatus.PENDING, message="ElectroCo server error")

    def _request(self, method: str, url: str, **kwargs) -> httpx.Response:
        try:
            return self._client.request(method, url, **kwargs)
        except httpx.TransportError as exc:  # timeout, connection refused, ...
            raise BillerTimeoutError(f"ElectroCo did not answer: {exc}") from exc

    @staticmethod
    def _error_code(response: httpx.Response) -> str | None:
        try:
            return response.json()["detail"]["code"]
        except (ValueError, KeyError, TypeError):
            return None