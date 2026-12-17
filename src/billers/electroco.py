"""ElectroCo V2 adapter: REST/JSON with HMAC-SHA256 request signing."""

import hashlib
import hmac
import json
import os
from decimal import Decimal
from urllib.parse import quote

import httpx

from .gateway import (
    BillerGateway,
    BillerResult,
    BillerStatus,
    BillerTimeoutError,
)

DEFAULT_BASE_URL = "http://localhost:9001"
DEFAULT_TIMEOUT_SECONDS = 10.0
DEFAULT_API_SECRET = "development-electroco-secret"
_INCONCLUSIVE_STATUS_CODES = {408, 409, 429}


class ElectroCoGateway(BillerGateway):
    def __init__(
        self,
        base_url: str = DEFAULT_BASE_URL,
        timeout: float = DEFAULT_TIMEOUT_SECONDS,
        client: httpx.Client | None = None,
        api_secret: str | None = None,
    ):
        self._client = client or httpx.Client(
            base_url=base_url,
            timeout=timeout,
        )
        self._api_secret = (
            api_secret
            or os.getenv("ELECTROCO_API_SECRET")
            or DEFAULT_API_SECRET
        )

    @classmethod
    def from_env(cls) -> "ElectroCoGateway":
        return cls(
            base_url=os.getenv("ELECTROCO_BASE_URL", DEFAULT_BASE_URL),
            timeout=float(
                os.getenv("BILLER_TIMEOUT_SECONDS", DEFAULT_TIMEOUT_SECONDS)
            ),
            api_secret=os.getenv(
                "ELECTROCO_API_SECRET",
                DEFAULT_API_SECRET,
            ),
        )

    @staticmethod
    def _to_piasters(amount: Decimal) -> int:
        if not isinstance(amount, Decimal):
            raise TypeError("amount must be Decimal")

        piasters = amount * Decimal(100)

        if piasters != piasters.to_integral_value():
            raise ValueError("amount cannot have more than two decimal places")

        return int(piasters)

    def _signature(self, method: str, path: str, body: bytes) -> str:
        canonical = f"{method.upper()}\n{path}\n".encode() + body

        return hmac.new(
            self._api_secret.encode("utf-8"),
            canonical,
            hashlib.sha256,
        ).hexdigest()

    def _request(
        self,
        method: str,
        path: str,
        payload: dict | None = None,
    ) -> httpx.Response:
        body = (
            json.dumps(payload, separators=(",", ":")).encode("utf-8")
            if payload is not None
            else b""
        )

        headers = {
            "X-API-Version": "2",
            "X-ElectroCo-Signature": self._signature(
                method,
                path,
                body,
            ),
        }

        if payload is not None:
            headers["Content-Type"] = "application/json"

        try:
            response = self._client.request(
                method,
                path,
                content=body,
                headers=headers,
            )
        except httpx.TransportError as exc:
            raise BillerTimeoutError(
                f"ElectroCo did not answer: {exc}"
            ) from exc

        if response.status_code in _INCONCLUSIVE_STATUS_CODES:
            raise BillerTimeoutError(
                f"ElectroCo answered {response.status_code}"
            )

        return response

    def send(
        self,
        external_reference: str,
        subscriber_number: str,
        amount: Decimal,
    ) -> BillerResult:
        path = "/payments"

        payload = {
            "transaction_reference": external_reference,
            "meter_id": subscriber_number,
            "amount_piasters": self._to_piasters(amount),
        }

        response = self._request("POST", path, payload)

        if response.status_code == 200:
            return BillerResult(BillerStatus.SUCCESS)

        if 400 <= response.status_code < 500:
            return BillerResult(
                BillerStatus.FAILED,
                error_code=self._error_code(response),
                message="ElectroCo refused the payment",
            )

        return BillerResult(
            BillerStatus.PENDING,
            message="ElectroCo server error",
        )

    def get_status(self, external_reference: str) -> BillerResult:
        path = f"/payments/{quote(external_reference, safe='')}"

        response = self._request("GET", path)

        if response.status_code == 200:
            return BillerResult(BillerStatus.SUCCESS)

        if response.status_code == 404:
            return BillerResult(BillerStatus.NOT_FOUND)

        if 400 <= response.status_code < 500:
            return BillerResult(
                BillerStatus.PENDING,
                error_code=self._error_code(response),
                message="ElectroCo rejected the status request",
            )

        return BillerResult(
            BillerStatus.PENDING,
            message="ElectroCo server error",
        )

    @staticmethod
    def _error_code(response: httpx.Response) -> str | None:
        try:
            return response.json()["detail"]["code"]
        except (ValueError, KeyError, TypeError):
            return None