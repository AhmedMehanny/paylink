from decimal import Decimal

import pytest

from src.accounts import repository
from src.accounts.exceptions import (
    HoldNotFoundError,
    InsufficientFundsError,
    InvalidHoldAmountError,
    InvalidHoldStatusError,
)
from src.accounts.models import (
    Agent,
    Hold,
    HoldStatus,
    LedgerEntry,
    LedgerEntryType,
    Wallet,
    WalletStatus,
    WalletTier,
)
from src.accounts.service import (
    capture_wallet_hold,
    create_wallet_hold,
    release_wallet_hold,
)
from src.payments.models import Payment, PaymentStatus


def test_register_customer(client):
    response = client.post(
        "/accounts/register",
        json={
            "full_name": "Test Customer",
            "mobile_number": "01012345678",
            "national_id": "29901011234567",
        },
    )

    assert response.status_code == 201
    assert response.json()["full_name"] == "Test Customer"


def test_register_duplicate_customer(client):
    customer = {
        "full_name": "Test Customer",
        "mobile_number": "01012345678",
        "national_id": "29901011234567",
    }

    client.post("/accounts/register", json=customer)
    response = client.post("/accounts/register", json=customer)

    assert response.status_code == 409


def test_get_customer(client):
    registration = client.post(
        "/accounts/register",
        json={
            "full_name": "Test Customer",
            "mobile_number": "01012345678",
            "national_id": "29901011234567",
        },
    )

    customer_id = registration.json()["id"]
    response = client.get(f"/accounts/{customer_id}")

    assert response.status_code == 200
    assert response.json()["id"] == customer_id


def test_get_wallet_balance(client):
    registration = client.post(
        "/accounts/register",
        json={
            "full_name": "Test Customer",
            "mobile_number": "01012345678",
            "national_id": "29901011234567",
        },
    )

    customer_id = registration.json()["id"]
    response = client.get(f"/accounts/{customer_id}/balance")

    assert response.status_code == 200
    assert response.json()["available_balance"] == "0.00"
    assert response.json()["held_balance"] == "0.00"


def test_register_invalid_mobile(client):
    response = client.post(
        "/accounts/register",
        json={
            "full_name": "Test Customer",
            "mobile_number": "12345678901",
            "national_id": "29901011234567",
        },
    )

    assert response.status_code == 422


def test_register_invalid_national_id(client):
    response = client.post(
        "/accounts/register",
        json={
            "full_name": "Test Customer",
            "mobile_number": "01012345678",
            "national_id": "12345",
        },
    )

    assert response.status_code == 422


def test_get_nonexistent_customer(client):
    response = client.get("/accounts/999")

    assert response.status_code == 404
    assert response.json()["detail"] == "Customer not found"


def test_get_balance_for_nonexistent_wallet(client):
    response = client.get("/accounts/999/balance")

    assert response.status_code == 404
    assert response.json()["detail"] == "Wallet not found"


def test_wallet_balance_with_credits_debits_and_holds(client, db_session):
    registration = client.post(
        "/accounts/register",
        json={
            "full_name": "Test Customer",
            "mobile_number": "01012345678",
            "national_id": "29901011234567",
        },
    )

    assert registration.status_code == 201
    customer_id = registration.json()["id"]

    wallet = (
        db_session.query(Wallet)
        .filter_by(customer_id=customer_id)
        .first()
    )

    assert wallet is not None

    db_session.add_all(
        [
            LedgerEntry(
                wallet_id=wallet.id,
                entry_type=LedgerEntryType.CREDIT,
                amount=Decimal("500.00"),
            ),
            LedgerEntry(
                wallet_id=wallet.id,
                entry_type=LedgerEntryType.DEBIT,
                amount=Decimal("150.00"),
            ),
            Hold(
                wallet_id=wallet.id,
                amount=Decimal("80.00"),
                status=HoldStatus.ACTIVE,
            ),
        ]
    )
    db_session.commit()

    response = client.get(f"/accounts/{customer_id}/balance")

    assert response.status_code == 200
    assert response.json()["available_balance"] == "270.00"
    assert response.json()["held_balance"] == "80.00"

def test_successful_kyc_upgrade(client):
    registration = client.post(
        "/accounts/register",
        json={
            "full_name": "Test Customer",
            "mobile_number": "01012345678",
            "national_id": "29901011234567",
        },
    )

    customer_id = registration.json()["id"]

    response = client.post(
        f"/accounts/{customer_id}/kyc",
        json={
            "full_name": "Test Customer",
            "national_id": "29901011234567",
        },
    )

    assert response.status_code == 200
    assert response.json()["tier"] == "Verified"
    assert response.json()["daily_spending_limit"] == "30000.00"


def test_failed_kyc_verification(client):
    registration = client.post(
        "/accounts/register",
        json={
            "full_name": "Test Customer",
            "mobile_number": "01012345678",
            "national_id": "29901011234567",
        },
    )

    customer_id = registration.json()["id"]

    response = client.post(
        f"/accounts/{customer_id}/kyc",
        json={
            "full_name": "Wrong Name",
            "national_id": "29901011234567",
        },
    )

    assert response.status_code == 400

def test_blocked_wallet_cannot_upgrade(client, db_session):
    registration = client.post(
        "/accounts/register",
        json={
            "full_name": "Test Customer",
            "mobile_number": "01012345678",
            "national_id": "29901011234567",
        },
    )

    customer_id = registration.json()["id"]
    wallet = db_session.query(Wallet).filter_by(
        customer_id=customer_id
    ).first()

    wallet.status = WalletStatus.BLOCKED
    db_session.commit()

    response = client.post(
        f"/accounts/{customer_id}/kyc",
        json={
            "full_name": "Test Customer",
            "national_id": "29901011234567",
        },
    )

    assert response.status_code == 403
    db_session.refresh(wallet)
    assert wallet.status == WalletStatus.BLOCKED


def test_already_verified_wallet_cannot_upgrade(client, db_session):
    registration = client.post(
        "/accounts/register",
        json={
            "full_name": "Test Customer",
            "mobile_number": "01012345678",
            "national_id": "29901011234567",
        },
    )

    customer_id = registration.json()["id"]
    wallet = db_session.query(Wallet).filter_by(
        customer_id=customer_id
    ).first()

    wallet.tier = WalletTier.VERIFIED
    db_session.commit()

    response = client.post(
        f"/accounts/{customer_id}/kyc",
        json={
            "full_name": "Test Customer",
            "national_id": "29901011234567",
        },
    )

    assert response.status_code == 409

def test_successful_simulated_card_top_up(client, db_session):
    registration = client.post(
        "/accounts/register",
        json={
            "full_name": "Test Customer",
            "mobile_number": "01012345678",
            "national_id": "29901011234567",
        },
    )

    customer_id = registration.json()["id"]

    wallet = db_session.query(Wallet).filter_by(
        customer_id=customer_id
    ).first()

    db_session.add(
        LedgerEntry(
            wallet_id=wallet.id,
            entry_type=LedgerEntryType.CREDIT,
            amount=Decimal("100.00"),
        )
    )
    db_session.commit()

    response = client.post(
        f"/accounts/{customer_id}/top-up",
        json={
            "amount": "250.00",
            "channel": "simulated_card",
        },
    )

    assert response.status_code == 201
    assert response.json()["amount"] == "250.00"
    assert response.json()["available_balance"] == "350.00"

    entries = db_session.query(LedgerEntry).filter_by(
        wallet_id=wallet.id
    ).all()

    assert len(entries) == 2
    assert entries[-1].entry_type == LedgerEntryType.CREDIT
    assert entries[-1].amount == Decimal("250.00")


def test_successful_agent_cash_top_up(client, db_session):
    registration = client.post(
        "/accounts/register",
        json={
            "full_name": "Test Customer",
            "mobile_number": "01012345678",
            "national_id": "29901011234567",
        },
    )

    customer_id = registration.json()["id"]

    wallet = db_session.query(Wallet).filter_by(
        customer_id=customer_id
    ).first()

    agent = Agent(
        full_name="Test Agent",
        is_active=True,
    )
    db_session.add(agent)
    db_session.commit()
    db_session.refresh(agent)

    db_session.add(
        LedgerEntry(
            wallet_id=wallet.id,
            entry_type=LedgerEntryType.CREDIT,
            amount=Decimal("100.00"),
        )
    )
    db_session.commit()

    response = client.post(
        f"/accounts/{customer_id}/top-up",
        json={
            "amount": "250.00",
            "channel": "agent_cash",
            "agent_id": agent.id,
        },
    )

    assert response.status_code == 201
    assert response.json()["amount"] == "250.00"
    assert response.json()["available_balance"] == "350.00"

    entries = db_session.query(LedgerEntry).filter_by(
        wallet_id=wallet.id
    ).all()

    assert len(entries) == 2
    assert entries[-1].entry_type == LedgerEntryType.CREDIT


def test_agent_cash_top_up_with_nonexistent_agent(client):
    registration = client.post(
        "/accounts/register",
        json={
            "full_name": "Test Customer",
            "mobile_number": "01012345678",
            "national_id": "29901011234567",
        },
    )

    customer_id = registration.json()["id"]

    response = client.post(
        f"/accounts/{customer_id}/top-up",
        json={
            "amount": "250.00",
            "channel": "agent_cash",
            "agent_id": 999,
        },
    )

    assert response.status_code == 403


def test_agent_cash_top_up_with_inactive_agent(client, db_session):
    registration = client.post(
        "/accounts/register",
        json={
            "full_name": "Test Customer",
            "mobile_number": "01012345678",
            "national_id": "29901011234567",
        },
    )

    customer_id = registration.json()["id"]

    agent = Agent(
        full_name="Inactive Agent",
        is_active=False,
    )
    db_session.add(agent)
    db_session.commit()
    db_session.refresh(agent)

    response = client.post(
        f"/accounts/{customer_id}/top-up",
        json={
            "amount": "250.00",
            "channel": "agent_cash",
            "agent_id": agent.id,
        },
    )

    assert response.status_code == 403


def test_top_up_rejects_zero_amount(client, db_session):
    registration = client.post(
        "/accounts/register",
        json={
            "full_name": "Test Customer",
            "mobile_number": "01012345678",
            "national_id": "29901011234567",
        },
    )

    customer_id = registration.json()["id"]

    wallet = db_session.query(Wallet).filter_by(
        customer_id=customer_id
    ).first()

    response = client.post(
        f"/accounts/{customer_id}/top-up",
        json={
            "amount": "0.00",
            "channel": "simulated_card",
        },
    )

    assert response.status_code == 422

    entries = db_session.query(LedgerEntry).filter_by(
        wallet_id=wallet.id
    ).all()

    assert len(entries) == 0



def test_get_transaction_history(client, db_session):
    registration = client.post(
        "/accounts/register",
        json={
            "full_name": "Test Customer",
            "mobile_number": "01012345678",
            "national_id": "29901011234567",
        },
    )

    customer_id = registration.json()["id"]

    wallet = db_session.query(Wallet).filter_by(
        customer_id=customer_id
    ).first()

    first_entry = LedgerEntry(
        wallet_id=wallet.id,
        entry_type=LedgerEntryType.CREDIT,
        amount=Decimal("100.00"),
    )

    second_entry = LedgerEntry(
        wallet_id=wallet.id,
        entry_type=LedgerEntryType.DEBIT,
        amount=Decimal("25.50"),
    )

    db_session.add_all([first_entry, second_entry])
    db_session.commit()

    response = client.get(
        f"/accounts/{customer_id}/transactions"
    )

    assert response.status_code == 200

    transactions = response.json()

    assert len(transactions) == 2

    # Newest transaction first
    assert transactions[0]["amount"] == "25.50"
    assert transactions[0]["entry_type"] == "Debit"
    assert transactions[0]["transaction_type"] == "BillPayment"

    assert transactions[1]["amount"] == "100.00"
    assert transactions[1]["entry_type"] == "Credit"
    assert transactions[1]["transaction_type"] == "TopUp"

    # Top-up is not associated with a payment
    assert transactions[1]["payment_status"] is None

    # Amounts use two decimal places
    for transaction in transactions:
        assert len(transaction["amount"].split(".")[1]) == 2
    assert transactions[0]["amount"] == "25.50"
    assert transactions[0]["entry_type"] == "Debit"
    assert transactions[1]["amount"] == "100.00"
    assert transactions[1]["entry_type"] == "Credit"

def test_transaction_history_includes_payment_status(
    client,
    db_session,
):
    registration = client.post(
        "/accounts/register",
        json={
            "full_name": "Test Customer",
            "mobile_number": "01012345678",
            "national_id": "29901011234567",
        },
    )

    customer_id = registration.json()["id"]

    wallet = db_session.query(Wallet).filter_by(
        customer_id=customer_id
    ).first()

    hold = Hold(
        wallet_id=wallet.id,
        amount=Decimal("25.50"),
        status=HoldStatus.CAPTURED,
    )

    db_session.add(hold)
    db_session.flush()

    payment = Payment(
        customer_id=customer_id,
        wallet_id=wallet.id,
        hold_id=hold.id,
        biller="ElectroCo",
        subscriber_number="01012345678",
        bill_amount=Decimal("25.50"),
        fee_amount=Decimal("0.00"),
        total_amount=Decimal("25.50"),
        status=PaymentStatus.COMPLETED,
        external_reference="test-payment-reference",
    )

    db_session.add(payment)
    db_session.flush()

    ledger_entry = LedgerEntry(
        wallet_id=wallet.id,
        hold_id=hold.id,
        entry_type=LedgerEntryType.DEBIT,
        amount=Decimal("25.50"),
    )

    db_session.add(ledger_entry)
    db_session.commit()

    response = client.get(
        f"/accounts/{customer_id}/transactions"
    )

    assert response.status_code == 200

    transactions = response.json()

    assert len(transactions) == 1
    assert transactions[0]["transaction_type"] == "BillPayment"
    assert transactions[0]["payment_status"] == PaymentStatus.COMPLETED.value
    
def test_get_empty_transaction_history(client):
    registration = client.post(
        "/accounts/register",
        json={
            "full_name": "Test Customer",
            "mobile_number": "01012345678",
            "national_id": "29901011234567",
        },
    )

    customer_id = registration.json()["id"]

    response = client.get(
        f"/accounts/{customer_id}/transactions"
    )

    assert response.status_code == 200
    assert response.json() == []


def test_get_transaction_history_for_nonexistent_customer(client):
    response = client.get("/accounts/999/transactions")

    assert response.status_code == 404

def test_create_wallet_hold_success(db_session):
    customer = repository.create_customer(
        db_session,
        full_name="Test Customer",
        mobile_number="01012345678",
        national_id="12345678901234",
    )
    db_session.flush()

    wallet = repository.get_wallet_by_customer_id(
        db_session,
        customer.id,
    )

    repository.create_ledger_entry(
        db_session,
        wallet.id,
        Decimal("100.00"),
    )
    db_session.commit()

    hold = create_wallet_hold(
        db_session,
        customer.id,
        Decimal("80.00"),
    )

    balances = repository.get_wallet_balances(
        db_session,
        wallet.id,
    )

    assert hold.amount == Decimal("80.00")
    assert hold.status == HoldStatus.ACTIVE
    assert balances["available_balance"] == Decimal("20.00")
    assert balances["held_balance"] == Decimal("80.00")


def test_create_wallet_hold_insufficient_funds(db_session):
    customer = repository.create_customer(
        db_session,
        full_name="Test Customer",
        mobile_number="01012345678",
        national_id="12345678901234",
    )
    db_session.flush()

    wallet = repository.get_wallet_by_customer_id(
        db_session,
        customer.id,
    )

    repository.create_ledger_entry(
        db_session,
        wallet.id,
        Decimal("100.00"),
    )
    db_session.commit()

    with pytest.raises(InsufficientFundsError):
        create_wallet_hold(
            db_session,
            customer.id,
            Decimal("150.00"),
        )

    assert db_session.query(Hold).filter_by(
        wallet_id=wallet.id
    ).count() == 0

    assert db_session.query(LedgerEntry).filter_by(
        wallet_id=wallet.id,
        entry_type=LedgerEntryType.DEBIT,
    ).count() == 0


def test_create_wallet_hold_rejects_zero_amount(db_session):
    customer = repository.create_customer(
        db_session,
        full_name="Test Customer",
        mobile_number="01012345678",
        national_id="12345678901234",
    )
    db_session.commit()

    with pytest.raises(InvalidHoldAmountError):
        create_wallet_hold(
            db_session,
            customer.id,
            Decimal("0.00"),
        )


def test_create_wallet_hold_rejects_negative_amount(db_session):
    customer = repository.create_customer(
        db_session,
        full_name="Test Customer",
        mobile_number="01012345678",
        national_id="12345678901234",
    )
    db_session.commit()

    with pytest.raises(InvalidHoldAmountError):
        create_wallet_hold(
            db_session,
            customer.id,
            Decimal("-10.00"),
        )


def test_capture_wallet_hold_success(db_session):
    customer = repository.create_customer(
        db_session,
        full_name="Test Customer",
        mobile_number="01012345678",
        national_id="12345678901234",
    )
    db_session.flush()

    wallet = repository.get_wallet_by_customer_id(
        db_session,
        customer.id,
    )

    repository.create_ledger_entry(
        db_session,
        wallet.id,
        Decimal("100.00"),
    )
    db_session.commit()

    hold = create_wallet_hold(
        db_session,
        customer.id,
        Decimal("80.00"),
    )

    captured_hold = capture_wallet_hold(
        db_session,
        hold.id,
    )

    balances = repository.get_wallet_balances(
        db_session,
        wallet.id,
    )

    assert captured_hold.status == HoldStatus.CAPTURED
    assert balances["available_balance"] == Decimal("20.00")
    assert balances["held_balance"] == Decimal("0.00")

    debits = db_session.query(LedgerEntry).filter_by(
        wallet_id=wallet.id,
        entry_type=LedgerEntryType.DEBIT,
    ).all()

    assert len(debits) == 1
    assert debits[0].amount == Decimal("80.00")


def test_release_wallet_hold_success(db_session):
    customer = repository.create_customer(
        db_session,
        full_name="Test Customer",
        mobile_number="01012345678",
        national_id="12345678901234",
    )
    db_session.flush()

    wallet = repository.get_wallet_by_customer_id(
        db_session,
        customer.id,
    )

    repository.create_ledger_entry(
        db_session,
        wallet.id,
        Decimal("100.00"),
    )
    db_session.commit()

    hold = create_wallet_hold(
        db_session,
        customer.id,
        Decimal("80.00"),
    )

    released_hold = release_wallet_hold(
        db_session,
        hold.id,
    )

    balances = repository.get_wallet_balances(
        db_session,
        wallet.id,
    )

    assert released_hold.status == HoldStatus.RELEASED
    assert balances["available_balance"] == Decimal("100.00")
    assert balances["held_balance"] == Decimal("0.00")

    debit_count = db_session.query(LedgerEntry).filter_by(
        wallet_id=wallet.id,
        entry_type=LedgerEntryType.DEBIT,
    ).count()

    assert debit_count == 0


def test_capture_already_captured_hold_fails(db_session):
    customer = repository.create_customer(
        db_session,
        full_name="Test Customer",
        mobile_number="01012345678",
        national_id="12345678901234",
    )
    db_session.flush()

    wallet = repository.get_wallet_by_customer_id(
        db_session,
        customer.id,
    )

    repository.create_ledger_entry(
        db_session,
        wallet.id,
        Decimal("100.00"),
    )
    db_session.commit()

    hold = create_wallet_hold(
        db_session,
        customer.id,
        Decimal("80.00"),
    )

    capture_wallet_hold(db_session, hold.id)

    with pytest.raises(InvalidHoldStatusError):
        capture_wallet_hold(db_session, hold.id)

    debit_count = db_session.query(LedgerEntry).filter_by(
        wallet_id=wallet.id,
        entry_type=LedgerEntryType.DEBIT,
    ).count()

    assert debit_count == 1


def test_release_already_released_hold_fails(db_session):
    customer = repository.create_customer(
        db_session,
        full_name="Test Customer",
        mobile_number="01012345678",
        national_id="12345678901234",
    )
    db_session.flush()

    wallet = repository.get_wallet_by_customer_id(
        db_session,
        customer.id,
    )

    repository.create_ledger_entry(
        db_session,
        wallet.id,
        Decimal("100.00"),
    )
    db_session.commit()

    hold = create_wallet_hold(
        db_session,
        customer.id,
        Decimal("80.00"),
    )

    release_wallet_hold(db_session, hold.id)

    with pytest.raises(InvalidHoldStatusError):
        release_wallet_hold(db_session, hold.id)

    balances = repository.get_wallet_balances(
        db_session,
        wallet.id,
    )

    assert balances["available_balance"] == Decimal("100.00")
    assert balances["held_balance"] == Decimal("0.00")


def test_capture_nonexistent_hold_fails(db_session):
    with pytest.raises(HoldNotFoundError):
        capture_wallet_hold(db_session, 99999)


def test_release_nonexistent_hold_fails(db_session):
    with pytest.raises(HoldNotFoundError):
        release_wallet_hold(db_session, 99999)


def test_create_wallet_hold_without_commit(db_session):
    customer = repository.create_customer(
        db_session,
        full_name="Test Customer",
        mobile_number="01012345678",
        national_id="12345678901234",
    )

    db_session.flush()

    wallet = repository.get_wallet_by_customer_id(
        db_session,
        customer.id,
    )

    repository.create_ledger_entry(
        db_session,
        wallet.id,
        Decimal("100.00"),
    )
    db_session.commit()

    wallet_id = wallet.id

    hold = create_wallet_hold(
        db_session,
        customer.id,
        Decimal("80.00"),
        commit=False,
    )

    assert hold.status == HoldStatus.ACTIVE

    db_session.rollback()

    assert db_session.query(Hold).filter_by(
        wallet_id=wallet_id
    ).count() == 0

    balances = repository.get_wallet_balances(
        db_session,
        wallet_id,
    )

    assert balances["available_balance"] == Decimal("100.00")
    assert balances["held_balance"] == Decimal("0.00")

def test_capture_wallet_hold_without_commit(db_session):
    customer = repository.create_customer(
        db_session,
        full_name="Test Customer",
        mobile_number="01012345678",
        national_id="12345678901234",
    )

    db_session.flush()

    wallet = repository.get_wallet_by_customer_id(
        db_session,
        customer.id,
    )

    repository.create_ledger_entry(
        db_session,
        wallet.id,
        Decimal("100.00"),
    )
    db_session.commit()

    wallet_id = wallet.id

    hold = create_wallet_hold(
        db_session,
        customer.id,
        Decimal("80.00"),
    )

    hold_id = hold.id

    captured_hold = capture_wallet_hold(
        db_session,
        hold_id,
        commit=False,
    )

    assert captured_hold.status == HoldStatus.CAPTURED

    db_session.rollback()

    hold = repository.get_hold(db_session, hold_id)

    assert hold.status == HoldStatus.ACTIVE

    debit_count = db_session.query(LedgerEntry).filter_by(
        wallet_id=wallet_id,
        entry_type=LedgerEntryType.DEBIT,
    ).count()

    assert debit_count == 0


def test_release_wallet_hold_without_commit(db_session):
    customer = repository.create_customer(
        db_session,
        full_name="Test Customer",
        mobile_number="01012345678",
        national_id="12345678901234",
    )

    db_session.flush()

    wallet = repository.get_wallet_by_customer_id(
        db_session,
        customer.id,
    )

    repository.create_ledger_entry(
        db_session,
        wallet.id,
        Decimal("100.00"),
    )
    db_session.commit()

    wallet_id = wallet.id

    hold = create_wallet_hold(
        db_session,
        customer.id,
        Decimal("80.00"),
    )

    hold_id = hold.id

    released_hold = release_wallet_hold(
        db_session,
        hold_id,
        commit=False,
    )

    assert released_hold.status == HoldStatus.RELEASED

    db_session.rollback()

    hold = repository.get_hold(db_session, hold_id)

    assert hold.status == HoldStatus.ACTIVE

    balances = repository.get_wallet_balances(
        db_session,
        wallet_id,
    )

    assert balances["available_balance"] == Decimal("20.00")
    assert balances["held_balance"] == Decimal("80.00")