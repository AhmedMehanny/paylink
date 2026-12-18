import json
import subprocess
from decimal import Decimal

from sqlalchemy import select

from src.accounts.models import Hold, HoldStatus, LedgerEntry, LedgerEntryType
from src.billers import registry
from src.billers.gateway import BillerGateway, BillerResult, BillerStatus
from src.fees import FeeCalculator
from src.main import app
from src.payments.models import PaymentEvent, PaymentStatus
from src.payments.router import get_fee_calculator


class SyntheticGateway(BillerGateway):
    def send(self, external_reference, subscriber_number, amount):
        return BillerResult(BillerStatus.SUCCESS)

    def get_status(self, external_reference):
        return BillerResult(BillerStatus.SUCCESS)


def test_test_only_biller_uses_existing_payment_lifecycle(
    client, db, make_customer, monkeypatch
):
    biller = "TestUtility"
    gateway = SyntheticGateway()
    previous_factory = registry._FACTORIES.get(biller)
    registry.register_gateway(biller, lambda: gateway)

    monkeypatch.setenv(
        "PAYLINK_FEE_RULES_JSON",
        json.dumps({biller: {"type": "fixed", "amount": "2.50"}}),
    )
    calculator = FeeCalculator()
    assert calculator.calculate("ElectroCo", Decimal("50.00")) == Decimal("2.50")
    assert calculator.calculate("AquaCo", Decimal("50.00")) == Decimal("2.50")
    assert calculator.calculate("TopUpNet", Decimal("100.00")) == Decimal("1.50")
    app.dependency_overrides[get_fee_calculator] = lambda: calculator
    customer = make_customer("500.00")

    try:
        response = client.post(
            "/payments",
            json={
                "customer_id": customer.id,
                "biller": biller,
                "subscriber_number": "12345",
                "bill_amount": "50.00",
            },
            headers={"Idempotency-Key": "hc8-test-utility-001"},
        )

        assert response.status_code == 201
        payment = response.json()
        assert payment["biller"] == biller
        assert payment["status"] == PaymentStatus.COMPLETED.value
        assert Decimal(payment["fee_amount"]) == Decimal("2.50")
        assert Decimal(payment["total_amount"]) == Decimal("52.50")

        events = db.scalars(
            select(PaymentEvent)
            .where(PaymentEvent.payment_id == payment["id"])
            .order_by(PaymentEvent.id)
        ).all()
        assert [event.to_status for event in events] == [
            PaymentStatus.INITIATED,
            PaymentStatus.FUNDS_HELD,
            PaymentStatus.SENT_TO_BILLER,
            PaymentStatus.COMPLETED,
        ]

        debits = db.scalars(
            select(LedgerEntry).where(
                LedgerEntry.wallet_id == customer.wallet.id,
                LedgerEntry.entry_type == LedgerEntryType.DEBIT,
            )
        ).all()
        assert len(debits) == 1
        assert debits[0].amount == Decimal("52.50")

        holds = db.scalars(
            select(Hold).where(Hold.wallet_id == customer.wallet.id)
        ).all()
        assert len(holds) == 1
        assert holds[0].status == HoldStatus.CAPTURED
    finally:
        registry.get_gateway.cache_clear()
        if previous_factory is None:
            registry._FACTORIES.pop(biller, None)
        else:
            registry._FACTORIES[biller] = previous_factory
        registry.get_gateway.cache_clear()


def test_hc8_dummy_biller_change_diff_is_test_only(tmp_path):
    repository = tmp_path / "scope-check"
    repository.mkdir()

    def git(*args):
        return subprocess.run(
            ["git", *args],
            cwd=repository,
            check=True,
            capture_output=True,
            text=True,
        ).stdout.strip()

    git("init", "--quiet")
    git("config", "user.name", "HC-8 test")
    git("config", "user.email", "hc8@example.invalid")
    (repository / "README.md").write_text("baseline\n", encoding="utf-8")
    git("add", "README.md")
    git("commit", "--quiet", "-m", "baseline")

    fixture_directory = repository / "tests" / "fixtures" / "hc8"
    fixture_directory.mkdir(parents=True)
    (fixture_directory / "adapter.py").write_text(
        "class SyntheticGateway: pass\n", encoding="utf-8"
    )
    (fixture_directory / "config.json").write_text(
        '{"TestUtility":{"type":"fixed","amount":"2.50"}}\n',
        encoding="utf-8",
    )
    git("add", "tests")
    git("commit", "--quiet", "-m", "add test-only biller")

    changed_files = git("diff", "--name-only", "HEAD^", "HEAD").splitlines()
    assert changed_files == [
        "tests/fixtures/hc8/adapter.py",
        "tests/fixtures/hc8/config.json",
    ]
    assert not any(
        path.startswith(("src/accounts/", "src/payments/", "src/fees/"))
        for path in changed_files
    )
