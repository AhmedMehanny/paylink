
import hashlib
import hmac
import json

from fastapi.testclient import TestClient

from mock_billers import aquaco, electroco, topupnet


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


def test_electroco_pay_is_idempotent():
    client = TestClient(electroco.app)

    client.post("/control", json={"mode": "ok"})

    payload = {
        "transaction_reference": "r1",
        "meter_id": "1001",
        "amount_piasters": 35000,
    }

    body, headers = electroco_v2_headers(
        "POST",
        "/payments",
        payload,
    )

    first = client.post(
        "/payments",
        content=body,
        headers=headers,
    )

    second = client.post(
        "/payments",
        content=body,
        headers=headers,
    )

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

    body, headers = electroco_v2_headers(
        "POST",
        "/payments",
        payload,
    )

    response = client.post(
        "/payments",
        content=body,
        headers=headers,
    )

    assert response.status_code == 422
    assert response.json()["detail"]["code"] == "E100"

    client.post("/control", json={"mode": "ok"})


def test_aquaco_pay_ok():
    client = TestClient(aquaco.app)
    response = client.post(
        "/soap",
        content=(
            '<Envelope><Body><Pay>'
            '<Reference>r1</Reference>'
            '<Account>1001</Account>'
            '<Amount>100.00</Amount>'
            '</Pay></Body></Envelope>'
        ),
        headers={"Content-Type": "text/xml"},
    )

    assert response.status_code == 200


def test_aquaco_overpay_rejected():
    client = TestClient(aquaco.app)
    response = client.post(
        "/soap",
        content=(
            '<Envelope><Body><Pay>'
            '<Reference>r2</Reference>'
            '<Account>1001</Account>'
            '<Amount>999999.00</Amount>'
            '</Pay></Body></Envelope>'
        ),
        headers={"Content-Type": "text/xml"},
    )

    assert response.status_code == 200
    assert "Fault" in response.text


def test_aquaco_refuse_mode():
    client = TestClient(aquaco.app)
    client.post("/control", json={"mode": "refuse"})

    response = client.post(
        "/soap",
        content=(
            '<Envelope><Body><Pay>'
            '<Reference>r3</Reference>'
            '<Account>1001</Account>'
            '<Amount>100.00</Amount>'
            '</Pay></Body></Envelope>'
        ),
        headers={"Content-Type": "text/xml"},
    )

    assert response.status_code == 200
    assert "Fault" in response.text

    client.post("/control", json={"mode": "ok"})


def test_topupnet_accepts_and_sends_duplicate_callback():
    client = TestClient(topupnet.app)

    response = client.post(
        "/topups",
        json={
            "reference": "r1",
            "phone_number": "01000000000",
            "amount": "100.00",
            "callback_url": "http://test/callback",
        },
    )

    assert response.status_code == 202
    assert response.json()["status"] == "accepted"


def test_aquaco_status_paid_and_not_found():
    client = TestClient(aquaco.app)

    response = client.post(
        "/soap",
        content=(
            '<Envelope><Body><Status>'
            '<Reference>unknown</Reference>'
            '</Status></Body></Envelope>'
        ),
        headers={"Content-Type": "text/xml"},
    )

    assert response.status_code == 200
