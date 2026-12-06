from datetime import date
from decimal import Decimal as D
import pytest 
from src.fees import FeeCalculator, Promotion

d = date(2026, 12, 3)

@pytest.mark.parametrize("biller,bill,fee", [
    ("ElectroCo", "350.00", "2.50"),
    ("AquaCo", "350.00", "2.50"),
    ("TopUpNet", "100.00", "1.50"),
    ("TopUpNet", "50.00", "1.00"),    # 0.75 -> minimum
    ("TopUpNet", "103.00", "1.55"),   # 1.545 half-up
    ("TopUpNet", "33.33", "1.00"),    # 0.49995 -> 0.50 -> minimum
    ("NetCo", "200.00", "2.00"),
    ("NetCo", "200.01", "4.00"),
])

def test_fee_examples(biller, bill, fee):
    assert FeeCalculator().calculate(biller, D(bill), d) == D(fee)

def test_total():
    assert FeeCalculator().total("TopUpNet", D("103.00"), d) == D("104.55")

def test_float_rejected():
    with pytest.raises(TypeError):
        FeeCalculator().calculate("TopUpNet", 100.0, d)

def test_promotion_inclusive_and_scoped():
    c = FeeCalculator()
    c.set_promotion(Promotion("AquaCo", date(2026, 12, 1), date(2026, 12, 7)))
    for day in (1, 3, 7):
        assert c.calculate("AquaCo", D("200"), date(2026, 12, day)) == D("0.00")
    assert c.calculate("AquaCo", D("200"), date(2026, 11, 30)) == D("2.50")
    assert c.calculate("AquaCo", D("200"), date(2026, 12, 8)) == D("2.50")
    assert c.calculate("ElectroCo", D("200"), d) == D("2.50")

def test_promotion_validation():
    Promotion("AquaCo", d, d)  # one-day promotion is allowed
    with pytest.raises(ValueError):
        Promotion("AquaCo", date(2026, 12, 1), date(2026, 11, 30))

def test_commission():
    c = FeeCalculator()
    assert c.commission(D("2.50")) == D("1.00")
    assert c.commission(D("1.67")) == D("0.67")   # 0.668 -> 0.67
    assert c.commission(D("0.00")) == D("0.00")   # promotion

def test_admin_change_without_redeploy():
    c = FeeCalculator()
    c.update_rule("ElectroCo", {"type": "fixed", "amount": "3.00"})
    assert c.total("ElectroCo", D("350"), d) == D("353.00")

def test_invalid_update_keeps_old_value():
    c = FeeCalculator()
    with pytest.raises(ValueError):
        c.update_rule("ElectroCo", {"type": "fixed", "amount": "-1"})
    assert c.calculate("ElectroCo", D("350"), d) == D("2.50")

