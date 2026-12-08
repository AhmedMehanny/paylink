
import json
from decimal import Decimal

import httpx
import pytest

from src.billers.gateway import BillerStatus, BillerTimeoutError
from src.billers.topupnet import TopUpNetGateway


CALLBACK_URL = "http://localhost:8000/payments/topupnet/callback"


def make_gateway(handler):
    client = httpx.Client(
        base_url="http://topupnet.test",
        transport=httpx.MockTransport(handler),
    )
    return TopUpNetGateway(
        callback_url=CALLBACK_URL,
        client=client,
    )


def test_send_accepted_sends_correct_json_payload():
    seen = {}

    def handler(request):
        seen["path"] = request.url.path
        seen["body"] = json.loads(request.content)
        return httpx.Response(
            202,
            json={"status": "accepted", "reference": "t1"},
        )

    result = make_gateway(handler).send(
        "t1", "01012345678", Decimal("150.00")
    )

    assert result.status == BillerStatus.PENDING
    assert seen["path"] == "/topups"
    assert seen["body"] == {
        "reference": "t1",
        "phone_number": "01012345678",
        "amount": "150.00",
        "callback_url": CALLBACK_URL,
    }


def test_send_accepted_is_pending_not_success():
    gateway = make_gateway(
        lambda r: httpx.Response(
            202, json={"status": "accepted", "reference": "t2"}
        )
    )

    result = gateway.send("t2", "01012345678", Decimal("50.00"))

    assert result.status == BillerStatus.PENDING


def test_send_client_error_maps_to_failed():
    gateway = make_gateway(
        lambda r: httpx.Response(422, json={"detail": "invalid phone"})
    )

    result = gateway.send("t3", "invalid", Decimal("50.00"))

    assert result.status == BillerStatus.FAILED


def test_send_server_error_is_pending():
    gateway = make_gateway(lambda r: httpx.Response(500))

    result = gateway.send("t4", "01012345678", Decimal("50.00"))

    assert result.status == BillerStatus.PENDING


def test_send_timeout_raises_biller_timeout_error():
    def handler(request):
        raise httpx.ReadTimeout("TopUpNet timeout", request=request)

    with pytest.raises(BillerTimeoutError):
        make_gateway(handler).send(
            "t5", "01012345678", Decimal("50.00")
        )


def test_get_status_returns_pending_when_no_status_api_exists():
    gateway = make_gateway(
        lambda r: pytest.fail("No HTTP request should be sent")
    )

    result = gateway.get_status("t6")

    assert result.status == BillerStatus.PENDING
