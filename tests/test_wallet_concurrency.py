import os
from concurrent.futures import ThreadPoolExecutor
from decimal import Decimal
from threading import Barrier

import pytest
from sqlalchemy import create_engine, select
from sqlalchemy.orm import sessionmaker

from src.accounts.exceptions import InsufficientFundsError
from src.accounts.models import (
    Customer,
    Hold,
    HoldStatus,
    LedgerEntry,
    LedgerEntryType,
    Wallet,
)
from src.accounts.service import create_wallet_hold
from src.shared.database import Base


@pytest.fixture
def postgres_session_factory():
    database_url = os.getenv("PAYLINK_TEST_DATABASE_URL")

    if not database_url:
        pytest.skip("PAYLINK_TEST_DATABASE_URL is not configured")

    if not database_url.endswith("/paylink_test"):
        pytest.fail("Tests must use the dedicated paylink_test database")

    engine = create_engine(database_url, pool_pre_ping=True)

    Base.metadata.create_all(bind=engine)

    TestingSessionLocal = sessionmaker(
        bind=engine,
        autoflush=False,
        autocommit=False,
    )

    yield TestingSessionLocal

    Base.metadata.drop_all(bind=engine)
    engine.dispose()


def test_concurrent_wallet_holds_prevent_negative_balance(
    postgres_session_factory,
):
    setup_db = postgres_session_factory()

    try:
        customer = Customer(
            full_name="Concurrency Test",
            mobile_number="01012345678",
            national_id="12345678901234",
        )
        setup_db.add(customer)
        setup_db.flush()

        wallet = Wallet(customer_id=customer.id)
        setup_db.add(wallet)
        setup_db.flush()

        setup_db.add(
            LedgerEntry(
                wallet_id=wallet.id,
                entry_type=LedgerEntryType.CREDIT,
                amount=Decimal("100.00"),
            )
        )

        setup_db.commit()
        customer_id = customer.id
        wallet_id = wallet.id
    finally:
        setup_db.close()

    barrier = Barrier(2)

    def attempt_hold():
        db = postgres_session_factory()

        try:
            barrier.wait(timeout=10)

            return create_wallet_hold(
                db,
                customer_id=customer_id,
                amount=Decimal("80.00"),
            )

        except InsufficientFundsError:
            return "insufficient_funds"

        finally:
            db.close()

    with ThreadPoolExecutor(max_workers=2) as executor:
        futures = [
            executor.submit(attempt_hold),
            executor.submit(attempt_hold),
        ]

        results = [future.result(timeout=20) for future in futures]

    successful_holds = [
        result for result in results
        if result != "insufficient_funds"
    ]

    rejected_requests = [
        result for result in results
        if result == "insufficient_funds"
    ]

    assert len(successful_holds) == 1
    assert len(rejected_requests) == 1

    verify_db = postgres_session_factory()

    try:
        holds = verify_db.scalars(
            select(Hold).where(Hold.wallet_id == wallet_id)
        ).all()

        debits = verify_db.scalars(
            select(LedgerEntry).where(
                LedgerEntry.wallet_id == wallet_id,
                LedgerEntry.entry_type == LedgerEntryType.DEBIT,
            )
        ).all()

        assert len(holds) == 1
        assert holds[0].status == HoldStatus.ACTIVE
        assert len(debits) == 0

        available = (
            Decimal("100.00")
            - sum(
                (hold.amount for hold in holds
                 if hold.status == HoldStatus.ACTIVE),
                Decimal("0.00"),
            )
        )

        assert available == Decimal("20.00")
        assert available >= Decimal("0.00")

    finally:
        verify_db.close()