from decimal import Decimal

from src.accounts.models import (
    Hold,
    HoldStatus,
    LedgerEntry,
    LedgerEntryType,
    Wallet,
    WalletStatus,
    WalletTier,
)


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