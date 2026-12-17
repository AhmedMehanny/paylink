import hashlib
import hmac
import json
from decimal import Decimal

import httpx
import pytest

from src.billers.electroco import ElectroCoGateway
from src.billers.gateway import BillerStatus, BillerTimeoutError

SECRET = "test-electroco-secret"


def make_gateway(handler):
    client = httpx.Client(
        base_url="http://electroco.test",
        transport=httpx.MockTransport(handler),
    )
    return ElectroCoGateway(client=client, api_secret=SECRET)


def test_send_v2_signs_request_and_converts_to_piasters():
    seen = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen["path"] = request.url.path
        seen["version"] = request.headers.get("X-API-Version")
        seen["signature"] = request.headers.get("X-ElectroCo-Signature")
        seen["raw_body"] = request.content
        seen["payload"] = json.loads(request.content)
        return httpx.Response(200, json={"status": "PAID"})

    result = make_gateway(handler).send("ref-1", "1001", Decimal("350.25"))

    canonical = b"POST\n/payments\n" + seen["raw_body"]
    expected_sig = hmac.new(
        SECRET.encode("utf-8"),
        canonical,
        hashlib.sha256,
    ).hexdigest()

    assert result.status == BillerStatus.SUCCESS
    assert seen["path"] == "/payments"
    assert seen["version"] == "2"
    assert seen["signature"] == expected_sig
    assert seen["payload"] == {
        "transaction_reference": "ref-1",
        "meter_id": "1001",
        "amount_piasters": 35025,
    }


def test_send_rejects_float_or_more_than_two_decimals():
    gateway = make_gateway(lambda r: httpx.Response(200))

    with pytest.raises(TypeError):
        gateway.send("ref-f", "1001", 10.5)

    with pytest.raises(ValueError):
        gateway.send("ref-d", "1001", Decimal("10.125"))


def test_send_422_maps_to_failed_with_error_code():
    gateway = make_gateway(
        lambda r: httpx.Response(
            422,
            json={"detail": {"code": "E100", "message": "Refused"}},
        )
    )

    result = gateway.send("ref-2", "1001", Decimal("100.00"))

    assert result.status == BillerStatus.FAILED
    assert result.error_code == "E100"


@pytest.mark.parametrize("status_code", [408, 409, 429])
def test_send_inconclusive_status_raises_timeout_error(status_code):
    gateway = make_gateway(lambda r: httpx.Response(status_code))

    with pytest.raises(BillerTimeoutError):
        gateway.send("ref-3", "1001", Decimal("100.00"))


def test_send_500_maps_to_pending():
    gateway = make_gateway(lambda r: httpx.Response(500))

    result = gateway.send("ref-4", "1001", Decimal("100.00"))

    assert result.status == BillerStatus.PENDING


def test_send_network_timeout_raises_biller_timeout_error():
    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ReadTimeout("timeout", request=request)

    with pytest.raises(BillerTimeoutError):
        make_gateway(handler).send("ref-5", "1001", Decimal("100.00"))


def test_get_status_maps_paid_not_found_and_401_safely():
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("/paid"):
            return httpx.Response(200, json={"status": "PAID"})
        if request.url.path.endswith("/missing"):
            return httpx.Response(404)
        return httpx.Response(
            401,
            json={"detail": {"code": "E_SIGNATURE", "message": "Bad sig"}},
        )

    gateway = make_gateway(handler)

    assert gateway.get_status("paid").status == BillerStatus.SUCCESS
    assert gateway.get_status("missing").status == BillerStatus.NOT_FOUND
    # Rejected status query must remain PENDING so held funds are not released.
    assert gateway.get_status("bad-auth").status == BillerStatus.PENDING