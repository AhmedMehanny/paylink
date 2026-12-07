"""AquaCo adapter: SOAP/XML over HTTP.

Implements the BillerGateway contract and hides everything AquaCo specific
(XML envelope, field names, fault codes). The rest of the system only sees
BillerResult / BillerTimeoutError.
"""
import os
from decimal import Decimal
from xml.etree import ElementTree

import httpx

from .gateway import (
    BillerGateway,
    BillerResult,
    BillerStatus,
    BillerTimeoutError,
)

DEFAULT_BASE_URL = "http://localhost:9002"
DEFAULT_TIMEOUT_SECONDS = 10.0
SOAP_HEADERS = {"Content-Type": "text/xml; charset=utf-8"}


class AquaCoGateway(BillerGateway):
    def __init__(
        self,
        base_url: str = DEFAULT_BASE_URL,
        timeout: float = DEFAULT_TIMEOUT_SECONDS,
        client: httpx.Client | None = None,
    ):
        self._client = client or httpx.Client(base_url=base_url, timeout=timeout)

    @classmethod
    def from_env(cls) -> "AquaCoGateway":
        return cls(
            base_url=os.getenv("AQUACO_BASE_URL", DEFAULT_BASE_URL),
            timeout=float(os.getenv("BILLER_TIMEOUT_SECONDS", DEFAULT_TIMEOUT_SECONDS)),
        )

    def send(
        self, external_reference: str, subscriber_number: str, amount: Decimal
    ) -> BillerResult:
        response = self._call(
            "Pay",
            AccountNo=subscriber_number,
            Ref=external_reference,
            Amount=str(amount),  # exact decimal, never float
        )
        root = self._parse(response)
        fault = self._fault(root)
        if fault is not None:
            return fault
        if (
            response.status_code == 200
            and root is not None
            and root.findtext(".//Result") == "OK"
        ):
            return BillerResult(BillerStatus.SUCCESS)
        # server error or unreadable answer: we do not know if AquaCo processed it
        return BillerResult(BillerStatus.PENDING, message="AquaCo answer unclear")

    def get_status(self, external_reference: str) -> BillerResult:
        response = self._call("Status", Ref=external_reference)
        root = self._parse(response)
        result = root.findtext(".//Result") if root is not None else None
        if response.status_code == 200 and result == "PAID":
            return BillerResult(BillerStatus.SUCCESS)
        if response.status_code == 200 and result == "NOT_FOUND":
            return BillerResult(BillerStatus.NOT_FOUND)
        return BillerResult(BillerStatus.PENDING, message="AquaCo answer unclear")

    def _call(self, action: str, **fields: str) -> httpx.Response:
        try:
            return self._client.post(
                "/soap", content=self._envelope(action, fields), headers=SOAP_HEADERS
            )
        except httpx.TransportError as exc:  # timeout, connection refused, ...
            raise BillerTimeoutError(f"AquaCo did not answer: {exc}") from exc

    @staticmethod
    def _envelope(action: str, fields: dict[str, str]) -> bytes:
        # built with ElementTree so special characters are escaped
        envelope = ElementTree.Element("Envelope")
        body = ElementTree.SubElement(envelope, "Body")
        ElementTree.SubElement(body, "Action").text = action
        for name, value in fields.items():
            ElementTree.SubElement(body, name).text = value
        return ElementTree.tostring(envelope, encoding="utf-8", xml_declaration=True)

    @staticmethod
    def _parse(response: httpx.Response) -> ElementTree.Element | None:
        try:
            return ElementTree.fromstring(response.content)
        except ElementTree.ParseError:
            return None

    @staticmethod
    def _fault(root: ElementTree.Element | None) -> BillerResult | None:
        if root is None or root.find(".//Fault") is None:
            return None
        return BillerResult(
            BillerStatus.FAILED,
            error_code=root.findtext(".//FaultCode"),
            message=root.findtext(".//FaultString"),
        )