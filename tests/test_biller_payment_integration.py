from decimal import Decimal

import httpx
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from mock_billers import aquaco, electroco, topupnet
from src.accounts import service as accounts_service
from src.accounts.models import Agent, AgentLedgerEntry
from src.billers.aquaco import AquaCoGateway
from src.billers.electroco import ElectroCoGateway
from src.billers.gateway import BillerTimeoutError
from src.billers.topupnet import TopUpNetGateway
from src.main import app
from src.payments.router import get_gateways


def asgi_transport(mock_app) -> httpx.MockTransport:
    mock_client = TestClient(mock_app)

    def handler(request: httpx.Request) -> httpx.Response:
        resp = mock_client.request(
            method=request.method,
            url=request.url.raw_path.decode("ascii"),
            headers=dict(request.headers),
            content=request.content,
        )
        return httpx.Response(
            status_code=resp.status_code,
            headers=dict(resp.headers),
            content=resp.content,
        )

    return httpx.MockTransport(handler)


@pytest.fixture(autouse=True)
def reset_mock_billers():
    electroco.PAID.clear()
    aquaco.PAID.clear()
    topupnet.SENT.clear()
    for module in (electroco, aquaco, topupnet):
        module.beh.mode = "ok"
        module.beh.delay = 0.0
    yield
    for module in (electroco, aquaco, topupnet):
        module.beh.mode = "ok"
        module.beh.delay = 0.0


def mock_gateway_resolver():
    gateways = {
        "ElectroCo": ElectroCoGateway(
            client=httpx.Client(
                base_url="http://electroco.mock",
                transport=asgi_transport(electroco.app),
            )
        ),
        "AquaCo": AquaCoGateway(
            client=httpx.Client(
                base_url="http://aquaco.mock",
                transport=asgi_transport(aquaco.app),
            )
        ),
        "TopUpNet": TopUpNetGateway(
            callback_url="http://paylink.test/payments/topupnet/callback",
            client=httpx.Client(
                base_url="http://topupnet.mock",
                transport=asgi_transport(topupnet.app),
            ),
        ),
    }
    return lambda biller: gateways[biller]


def test_default_gateway_resolver_uses_real_adapters():
    resolver = get_gateways()

    assert isinstance(resolver("ElectroCo"), ElectroCoGateway)
    assert isinstance(resolver("AquaCo"), AquaCoGateway)
    assert isinstance(resolver("TopUpNet"), TopUpNetGateway)


def test_electroco_v2_success_with_fee_and_agent_commission(
    client,
    db,
    make_customer,
):
    customer = make_customer("1000.00")
    agent = Agent(full_name="Biller Agent", is_active=True)
    db.add(agent)
    db.commit()
    db.refresh(agent)

    app.dependency_overrides[get_gateways] = mock_gateway_resolver

    response = client.post(
        "/payments",
        json={
            "customer_id": customer.id,
            "agent_id": agent.id,
            "biller": "ElectroCo",
            "subscriber_number": "10001",
            "bill_amount": "350.00",
        },
        headers={"Idempotency-Key": "int-electro-ok-001"},
    )

    assert response.status_code == 201
    body = response.json()
    assert body["status"] == "Completed"
    assert Decimal(body["fee_amount"]) == Decimal("2.50")
    assert Decimal(body["total_amount"]) == Decimal("352.50")
    assert accounts_service.get_wallet_balance(db, customer.id) == {
        "available_balance": Decimal("647.50"),
        "held_balance": Decimal("0.00"),
    }
    entries = db.scalars(
        select(AgentLedgerEntry).where(
            AgentLedgerEntry.payment_id == body["id"]
        )
    ).all()
    assert len(entries) == 1
    assert entries[0].amount == Decimal("1.00")


def test_electroco_refusal_refunds_and_skips_commission(
    client,
    db,
    make_customer,
):
    customer = make_customer("1000.00")
    agent = Agent(full_name="Refuse Agent", is_active=True)
    db.add(agent)
    db.commit()
    db.refresh(agent)

    electroco.beh.mode = "refuse"
    app.dependency_overrides[get_gateways] = mock_gateway_resolver

    response = client.post(
        "/payments",
        json={
            "customer_id": customer.id,
            "agent_id": agent.id,
            "biller": "ElectroCo",
            "subscriber_number": "10001",
            "bill_amount": "100.00",
        },
        headers={"Idempotency-Key": "int-electro-fail-001"},
    )

    assert response.status_code == 201
    body = response.json()
    assert body["status"] == "Refunded"
    assert body["error_code"] == "E100"
    assert accounts_service.get_wallet_balance(db, customer.id) == {
        "available_balance": Decimal("1000.00"),
        "held_balance": Decimal("0.00"),
    }
    assert db.scalars(select(AgentLedgerEntry)).all() == []


def test_electroco_timeout_keeps_funds_held_in_unknown(
    client,
    db,
    make_customer,
):
    customer = make_customer("1000.00")

    def timeout_handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ReadTimeout("biller silent", request=request)

    timeout_gateway = ElectroCoGateway(
        client=httpx.Client(
            base_url="http://electroco.mock",
            transport=httpx.MockTransport(timeout_handler),
        )
    )
    app.dependency_overrides[get_gateways] = lambda: (
        lambda biller: timeout_gateway
    )

    response = client.post(
        "/payments",
        json={
            "customer_id": customer.id,
            "biller": "ElectroCo",
            "subscriber_number": "10001",
            "bill_amount": "100.00",
        },
        headers={"Idempotency-Key": "int-electro-timeout-001"},
    )

    assert response.status_code == 201
    assert response.json()["status"] == "Unknown"
    assert accounts_service.get_wallet_balance(db, customer.id) == {
        "available_balance": Decimal("897.50"),
        "held_balance": Decimal("102.50"),
    }

    # Verify the gateway raises BillerTimeoutError directly as expected.
    with pytest.raises(BillerTimeoutError):
        timeout_gateway.send("ext-check", "10001", Decimal("10.00"))


def test_aquaco_soap_success_and_fault_rejection(client, db, make_customer):
    customer = make_customer("1000.00")
    app.dependency_overrides[get_gateways] = mock_gateway_resolver

    ok_res = client.post(
        "/payments",
        json={
            "customer_id": customer.id,
            "biller": "AquaCo",
            "subscriber_number": "10002",
            "bill_amount": "200.00",
        },
        headers={"Idempotency-Key": "int-aqua-ok-001"},
    )
    assert ok_res.status_code == 201
    assert ok_res.json()["status"] == "Completed"
    assert Decimal(ok_res.json()["total_amount"]) == Decimal("202.50")

    fault_res = client.post(
        "/payments",
        json={
            "customer_id": customer.id,
            "biller": "AquaCo",
            "subscriber_number": "99999",
            "bill_amount": "100.00",
        },
        headers={"Idempotency-Key": "int-aqua-fault-001"},
    )
    assert fault_res.status_code == 201
    assert fault_res.json()["status"] == "Refunded"
    assert fault_res.json()["error_code"] == "A404"


def test_topupnet_async_and_duplicate_callback_with_commission(
    client,
    db,
    make_customer,
):
    customer = make_customer("1000.00")
    agent = Agent(full_name="TopUp Agent", is_active=True)
    db.add(agent)
    db.commit()
    db.refresh(agent)

    app.dependency_overrides[get_gateways] = mock_gateway_resolver

    res = client.post(
        "/payments",
        json={
            "customer_id": customer.id,
            "agent_id": agent.id,
            "biller": "TopUpNet",
            "subscriber_number": "01012345678",
            "bill_amount": "103.00",
        },
        headers={"Idempotency-Key": "int-topup-001"},
    )

    assert res.status_code == 201
    body = res.json()
    assert body["status"] == "Unknown"
    assert Decimal(body["fee_amount"]) == Decimal("1.55")
    assert Decimal(body["total_amount"]) == Decimal("104.55")
    assert accounts_service.get_wallet_balance(db, customer.id) == {
        "available_balance": Decimal("895.45"),
        "held_balance": Decimal("104.55"),
    }

    cb_payload = {
        "reference": body["external_reference"],
        "status": "success",
    }
    first_cb = client.post("/payments/topupnet/callback", json=cb_payload)
    second_cb = client.post("/payments/topupnet/callback", json=cb_payload)

    assert first_cb.status_code == 200
    assert second_cb.status_code == 200
    assert accounts_service.get_wallet_balance(db, customer.id) == {
        "available_balance": Decimal("895.45"),
        "held_balance": Decimal("0.00"),
    }

    entries = db.scalars(
        select(AgentLedgerEntry).where(
            AgentLedgerEntry.payment_id == body["id"]
        )
    ).all()
    assert len(entries) == 1
    assert entries[0].amount == Decimal("0.62")


def test_topupnet_failed_callback_releases_hold(client, db, make_customer):
    customer = make_customer("1000.00")
    app.dependency_overrides[get_gateways] = mock_gateway_resolver

    res = client.post(
        "/payments",
        json={
            "customer_id": customer.id,
            "biller": "TopUpNet",
            "subscriber_number": "01012345678",
            "bill_amount": "50.00",
        },
        headers={"Idempotency-Key": "int-topup-fail-001"},
    )
    body = res.json()
    assert body["status"] == "Unknown"
    assert Decimal(body["fee_amount"]) == Decimal("1.00")

    cb = client.post(
        "/payments/topupnet/callback",
        json={"reference": body["external_reference"], "status": "failed"},
    )
    assert cb.status_code == 200
    assert accounts_service.get_wallet_balance(db, customer.id) == {
        "available_balance": Decimal("1000.00"),
        "held_balance": Decimal("0.00"),
    }