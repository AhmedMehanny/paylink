from decimal import Decimal
from xml.etree import ElementTree

import httpx
import pytest

from src.billers.aquaco import AquaCoGateway
from src.billers.gateway import BillerStatus, BillerTimeoutError


def make_gateway(handler):
    client = httpx.Client(
        base_url="http://aquaco.test",
        transport=httpx.MockTransport(handler),
    )
    return AquaCoGateway(client=client)


def soap_response(body, status_code=200):
    xml = f"<Envelope><Body>{body}</Body></Envelope>"
    return httpx.Response(
        status_code, text=xml, headers={"content-type": "text/xml"}
    )


def fault_response(code, message, status_code=200):
    return soap_response(
        f"<Fault><FaultCode>{code}</FaultCode>"
        f"<FaultString>{message}</FaultString></Fault>",
        status_code,
    )


def raise_timeout(request):
    raise httpx.ReadTimeout("AquaCo took too long", request=request)


def test_send_success_builds_soap_pay_request():
    seen = {}

    def handler(request):
        root = ElementTree.fromstring(request.content)
        seen["action"] = root.findtext(".//Action")
        seen["account"] = root.findtext(".//AccountNo")
        seen["ref"] = root.findtext(".//Ref")
        seen["amount"] = root.findtext(".//Amount")
        return soap_response("<PayResponse><Result>OK</Result></PayResponse>")

    result = make_gateway(handler).send("a1", "W-77", Decimal("200.00"))

    assert result.status == BillerStatus.SUCCESS
    assert seen == {
        "action": "Pay",
        "account": "W-77",
        "ref": "a1",
        "amount": "200.00",
    }


def test_send_soap_fault_maps_to_failed_with_code():  # HC-3
    result = make_gateway(lambda r: fault_response("A500", "refused")).send(
        "a2", "W-77", Decimal("200.00")
    )

    assert result.status == BillerStatus.FAILED
    assert result.error_code == "A500"
    assert result.message == "refused"


def test_send_overpayment_fault_maps_to_failed():
    result = make_gateway(
        lambda r: fault_response("A201", "amount exceeds bill")
    ).send("a3", "W-77", Decimal("250.00"))

    assert result.status == BillerStatus.FAILED
    assert result.error_code == "A201"


def test_send_fault_with_http_500_is_still_failed():
    # real SOAP servers return faults with HTTP 500
    result = make_gateway(
        lambda r: fault_response("A500", "refused", status_code=500)
    ).send("a4", "W-77", Decimal("200.00"))

    assert result.status == BillerStatus.FAILED


def test_send_timeout_raises_biller_timeout_error():
    with pytest.raises(BillerTimeoutError):
        make_gateway(raise_timeout).send("a5", "W-77", Decimal("200.00"))


def test_send_connection_error_is_treated_as_unknown_outcome():
    def handler(request):
        raise httpx.ConnectError("biller down", request=request)

    with pytest.raises(BillerTimeoutError):
        make_gateway(handler).send("a6", "W-77", Decimal("200.00"))


def test_send_server_error_without_fault_is_pending():
    result = make_gateway(lambda r: httpx.Response(500)).send(
        "a7", "W-77", Decimal("200.00")
    )

    assert result.status == BillerStatus.PENDING


def test_send_garbage_response_is_pending_never_failed():
    result = make_gateway(lambda r: httpx.Response(200, text="not xml")).send(
        "a8", "W-77", Decimal("200.00")
    )

    assert result.status == BillerStatus.PENDING


def test_subscriber_number_is_xml_escaped():
    seen = {}

    def handler(request):
        root = ElementTree.fromstring(request.content)
        seen["account"] = root.findtext(".//AccountNo")
        return soap_response("<PayResponse><Result>OK</Result></PayResponse>")

    make_gateway(handler).send("a9", "W&<77>", Decimal("10.00"))

    assert seen["account"] == "W&<77>"


def test_get_status_paid_and_not_found():
    def handler(request):
        root = ElementTree.fromstring(request.content)
        assert root.findtext(".//Action") == "Status"
        known = root.findtext(".//Ref") == "known"
        result = "PAID" if known else "NOT_FOUND"
        return soap_response(
            f"<StatusResponse><Result>{result}</Result></StatusResponse>"
        )

    gateway = make_gateway(handler)
    assert gateway.get_status("known").status == BillerStatus.SUCCESS
    assert gateway.get_status("missing").status == BillerStatus.NOT_FOUND


def test_get_status_timeout_raises():
    with pytest.raises(BillerTimeoutError):
        make_gateway(raise_timeout).get_status("a10")


def test_default_timeout_is_ten_seconds():
    gateway = AquaCoGateway(base_url="http://aquaco.test")
    assert gateway._client.timeout == httpx.Timeout(10.0)