"""Fee strategies (Strategy pattern) + factory from config. Decimal only, never float."""

from dataclasses import dataclass
from datetime import date
from decimal import ROUND_HALF_UP, Decimal

CENT = Decimal("0.01")


def money(v: Decimal) -> Decimal:
    """Single rounding rule: ROUND_HALF_UP to 2 places."""
    if not isinstance(v, Decimal):
        raise TypeError("money values must be Decimal, never float")
    return v.quantize(CENT, rounding=ROUND_HALF_UP)


@dataclass(frozen=True)
class FixedFee:
    amount: Decimal

    def fee(self, bill: Decimal) -> Decimal:
        return money(self.amount)

@dataclass(frozen=True)
class PercentageFee:
    rate: Decimal      # 0.015 = 1.5%
    minimum: Decimal

    def fee(self, bill: Decimal) -> Decimal:
        # round ONCE at the end, then apply the minimum (US-39)
        return max(money(bill * self.rate), money(self.minimum))

@dataclass(frozen=True)
class TieredFee:
    tiers: tuple  # ((upper_limit_inclusive, fee), ...) ascending
    above: Decimal

    def fee(self, bill: Decimal) -> Decimal:
        for upper, fee in self.tiers:
            if bill <= upper:
                return money(fee)
        return money(self.above)

@dataclass(frozen=True)
class Promotion:
    """One biller, one start, one end (both inclusive, Cairo dates)."""
    biller: str
    start: date
    end: date

    def __post_init__(self):
        if self.end < self.start:
            raise ValueError("promotion end date is before start date")

    def applies(self, biller: str, on: date) -> bool:
        return biller == self.biller and self.start <= on <= self.end

def rule_from_config(cfg: dict):
    """Factory: build a fee rule from a config dict (US-42: no code change)."""
    t = cfg["type"]
    if t == "fixed":
        return FixedFee(Decimal(cfg["amount"]))
    if t == "percentage":
        return PercentageFee(Decimal(cfg["rate"]), Decimal(cfg["minimum"]))
    if t == "tiered":
        tiers = tuple((Decimal(u), Decimal(f)) for u, f in cfg["tiers"])
        return TieredFee(tiers, Decimal(cfg["above"]))
    raise ValueError(f"unknown fee type: {t}")



