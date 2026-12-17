
from decimal import Decimal

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from src.accounts import models  # noqa: F401
from src.accounts import service as accounts_service
from src.accounts.schemas import CustomerCreate, TopUpRequest
from src.billers.gateway import FakeBillerGateway
from src.fees import FeeCalculator
from src.main import app
from src.payments import models as payments_models  # noqa: F401
from src.shared.database import Base, get_db


@pytest.fixture
def calculator():
    return FeeCalculator()


@pytest.fixture
def gateway():
    return FakeBillerGateway()


@pytest.fixture
def gateways(gateway):
    return lambda biller: gateway


@pytest.fixture
def test_db():
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )

    TestingSessionLocal = sessionmaker(
        bind=engine,
        autoflush=False,
        autocommit=False,
    )

    Base.metadata.create_all(bind=engine)

    yield TestingSessionLocal

    Base.metadata.drop_all(bind=engine)
    engine.dispose()


@pytest.fixture
def client(test_db):
    def override_get_db():
        db = test_db()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[get_db] = override_get_db

    with TestClient(app) as test_client:
        yield test_client

    app.dependency_overrides.clear()


@pytest.fixture
def db_session(test_db):
    db = test_db()
    try:
        yield db
    finally:
        db.close()


@pytest.fixture
def db(db_session):
    """Alias used by the payments tests."""
    return db_session


@pytest.fixture
def make_customer(db_session):
    counter = {"n": 0}

    def _make(balance: str = "1000.00"):
        counter["n"] += 1
        n = counter["n"]

        customer = accounts_service.register_customer(
            db_session,
            CustomerCreate(
                full_name=f"Test User {n}",
                mobile_number=f"0101234{n:04d}",
                national_id=f"{n:014d}",
            ),
        )

        if Decimal(balance) > 0:
            accounts_service.top_up_wallet(
                db_session,
                customer.id,
                TopUpRequest(
                    amount=Decimal(balance),
                    channel="simulated_card",
                ),
            )

        return customer

    return _make
