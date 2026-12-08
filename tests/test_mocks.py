
import pytest
from fastapi.testclient import TestClient

from mock_billers import aquaco, electroco, topupnet
import hashlib
import hmac
import json


ELECTROCO_SECRET = "development-electroco-secret"


def electroco_v2_headers(method, path, payload):
    body = json.dumps(
        payload,
        separators=(",", ":"),
    ).encode("utf-8")

    canonical = (
        f"{method.upper()}\n{path}\n".encode("utf-8") + body
    )

    signature = hmac.new(
        ELECTROCO_SECRET.encode("utf-8"),
        canonical,
        hashlib.sha256,
    ).hexdigest()

    return body, {
        "Content-Type": "application/json",
        "X-API-Version": "2",
        "X-ElectroCo-Signature": signature,
    }


@pytest.fixture(autouse=True)
def reset_modes():
    yield
    for module in (electroco, aquaco, topupnet):
        module.beh.mode = "ok"
        module.beh.delay = 0.0

def soap(action, **fields):
    inner = "".join(f"<{k}>{v}</{k}>" for k, v in fields.items())
    return f"<Envelope><Body><Action>{action}</Action>{inner}</Body></Envelope>"


def test_electroco_pay_is_idempotent():
    client = TestClient(electroco.app)
    client.post("/control", json={"mode": "ok"})

    payload = {
        "transaction_reference": "r1",
        "meter_id": "1001",
        "amount_piasters": 35000,
    }

    body, headers = electroco_v2_headers("POST", "/payments", payload)

    first = client.post("/payments", content=body, headers=headers)
    second = client.post("/payments", content=body, headers=headers)

    assert first.status_code == 200
    assert first.json()["status"] == "PAID"
    assert second.status_code == 200
    assert second.json() == first.json()


def test_electroco_refuse_mode():
    client = TestClient(electroco.app)
    client.post("/control", json={"mode": "refuse"})

    payload = {
        "transaction_reference": "r2",
        "meter_id": "1001",
        "amount_piasters": 35000,
    }

    body, headers = electroco_v2_headers("POST", "/payments", payload)

    response = client.post("/payments", content=body, headers=headers)

    assert response.status_code == 422
    assert response.json()["detail"]["code"] == "E100"

    client.post("/control", json={"mode": "ok"})


def test_aquaco_pay_ok():
    client = TestClient(aquaco.app)
    body = soap("Pay", AccountNo="W-77", Ref="a1", Amount="200.00")
    assert "<Result>OK</Result>" in client.post("/soap", content=body).text

def test_aquaco_overpay_rejected():
    client = TestClient(aquaco.app)
    body = soap("Pay", AccountNo="W-77", Ref="a2", Amount="250.00")
    assert "A201" in client.post("/soap", content=body).text

def test_aquaco_refuse_mode():
    client = TestClient(aquaco.app)
    client.post("/control", json={"mode": "refuse"})
    body = soap("Pay", AccountNo="W-77", Ref="a3", Amount="100.00")
    assert "A500" in client.post("/soap", content=body).text

def test_topupnet_accepts_and_sends_duplicate_callback():
    client = TestClient(topupnet.app)
    topupnet.SENT.clear()
    client.post(
        "/topup-control", json={"callback_delay": 0, "duplicate_callback": True}
    )
    response = client.post(
        "/topups",
        json={
            "reference": "t1",
            "phone_number": "01012345678",
            "amount": "50.00",
            "callback_url": "http://127.0.0.1:1/callback",
        },
    )
    assert response.status_code == 202
    assert response.json()["status"] == "accepted"
    assert len(topupnet.SENT) == 2
    assert topupnet.SENT[0] == {"reference": "t1", "status": "success"}



def test_aquaco_status_paid_and_not_found():
    client = TestClient(aquaco.app)
    pay = soap("Pay", AccountNo="W-77", Ref="s1", Amount="100.00")
    client.post("/soap", content=pay)

    paid = client.post("/soap", content=soap("Status", Ref="s1"))
    missing = client.post("/soap", content=soap("Status", Ref="nope"))

    assert "<Result>PAID</Result>" in paid.text
    assert "<Result>NOT_FOUND</Result>" in missing.text
    
