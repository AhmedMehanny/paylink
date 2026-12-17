import os
from decimal import Decimal

import httpx

from src.billers.gateway import (
    BillerGateway,
    BillerResult,
    BillerStatus,
    BillerTimeoutError,
)

DEFAULT_BASE_URL = "http://localhost:9003"
DEFAULT_CALLBACK_URL = "http://localhost:8000/payments/topupnet/callback"
DEFAULT_TIMEOUT_SECONDS = 10.0
_INCONCLUSIVE_STATUS_CODES = {408, 409, 429}


class TopUpNetGateway(BillerGateway):
    def __init__(
        self,
        callback_url: str,
        base_url: str = DEFAULT_BASE_URL,
        timeout: float = DEFAULT_TIMEOUT_SECONDS,
        client: httpx.Client | None = None,
    ):
        self.callback_url = callback_url
        self.client = client or httpx.Client(
            base_url=base_url,
            timeout=timeout,
        )

    @classmethod
    def from_env(cls):
        return cls(
            base_url=os.getenv("TOPUPNET_BASE_URL", DEFAULT_BASE_URL),
            callback_url=os.getenv(
                "TOPUPNET_CALLBACK_URL",
                DEFAULT_CALLBACK_URL,
            ),
            timeout=float(
                os.getenv(
                    "BILLER_TIMEOUT_SECONDS",
                    DEFAULT_TIMEOUT_SECONDS,
                )
            ),
        )

    def send(
        self,
        external_reference: str,
        subscriber_number: str,
        amount: Decimal,
    ) -> BillerResult:
        payload = {
            "reference": external_reference,
            "phone_number": subscriber_number,
            "amount": str(amount),
            "callback_url": self.callback_url,
        }

        try:
            response = self.client.post("/topups", json=payload)
        except httpx.TransportError as exc:
            raise BillerTimeoutError(
                "TopUpNet request failed"
            ) from exc

        if response.status_code == 202:
            return BillerResult(
                status=BillerStatus.PENDING,
                message="TopUpNet accepted the request; awaiting callback",
            )

        if response.status_code in _INCONCLUSIVE_STATUS_CODES:
            return BillerResult(
                status=BillerStatus.PENDING,
                message="TopUpNet response is inconclusive",
            )

        if 400 <= response.status_code < 500:
            return BillerResult(
                status=BillerStatus.FAILED,
                error_code=str(response.status_code),
                message="TopUpNet rejected the request",
            )

        return BillerResult(
            status=BillerStatus.PENDING,
            message="TopUpNet response is inconclusive",
        )

    def get_status(self, external_reference: str) -> BillerResult:
        # TopUpNet does not provide a status endpoint.
        # The final result is received through the callback.
        return BillerResult(
            status=BillerStatus.PENDING,
            message="Waiting for TopUpNet callback",
        )