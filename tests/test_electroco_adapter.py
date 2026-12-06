import json
from decimal import Decimal

import httpx
import pytest

from src.billers.electroco import ElectroCoGateway
from src.billers.gateway import BillerStatus, BillerTimeoutError


def make_gateway(handler):
    client = httpx.Client(
        base_url="http://electroco.test",
        transport=httpx.MockTransport(handler),
    )
    return ElectroCoGateway(client=client)

def raise_timeout(request):
    raise httpx.ReadTimeout("ElectroCo took too long", request=request)

def test_send_success_sends_exact_decimal_amount():
    seen = {}

    def handler(request):
        seen["body"] = json.loads(request.content)
        return httpx.Response(200, json={"status": "PAID", "reference": "r1"})

    result = make_gateway(handler).send("r1", "1001", Decimal("350.00"))

    assert result.status == BillerStatus.SUCCESS
    assert seen["body"] == {
        "reference": "r1",
        "meter_number": "1001",
        "amount": "350.00",
    }

def test_send_refused_maps_to_failed_with_error_code():
    def handler(request):
        body = {"detail": {"status": "REFUSED", "code": "E100"}}
        return httpx.Response(422, json=body)

    result = make_gateway(handler).send("r2", "1001", Decimal("350.00"))

    assert result.status == BillerStatus.FAILED
    assert result.error_code == "E100"

def test_send_timeout_raises_biller_timeout_error():  # HC-2
    with pytest.raises(BillerTimeoutError):
        make_gateway(raise_timeout).send("r3", "1001", Decimal("350.00"))

def test_send_connection_error_is_treated_as_unknown_outcome():
    def handler(request):
        raise httpx.ConnectError("biller down", request=request)

    with pytest.raises(BillerTimeoutError):
        make_gateway(handler).send("r4", "1001", Decimal("350.00"))

def test_send_server_error_is_pending_never_failed():
    result = make_gateway(lambda r: httpx.Response(500)).send(
        "r5", "1001", Decimal("350.00")
    )

    assert result.status == BillerStatus.PENDING

def test_get_status_found_and_not_found():
    def handler(request):
        if request.url.path == "/payments/known":
            return httpx.Response(200, json={"status": "PAID"})
        return httpx.Response(404, json={"detail": "not found"})

    gateway = make_gateway(handler)
    assert gateway.get_status("known").status == BillerStatus.SUCCESS
    assert gateway.get_status("missing").status == BillerStatus.NOT_FOUND

def test_get_status_timeout_raises():
    with pytest.raises(BillerTimeoutError):
        make_gateway(raise_timeout).get_status("r6")


def test_default_timeout_is_ten_seconds():
    gateway = ElectroCoGateway(base_url="http://electroco.test")
    assert gateway._client.timeout == httpx.Timeout(10.0)

    