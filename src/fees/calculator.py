import json
import os
from datetime import date, datetime
from decimal import Decimal
from zoneinfo import ZoneInfo

from .rules import Promotion, money, rule_from_config

DEFAULT_CONFIG = {
    "ElectroCo": {"type": "fixed", "amount": "2.50"},
    "AquaCo": {"type": "fixed", "amount": "2.50"},
    "TopUpNet": {"type": "percentage", "rate": "0.015", "minimum": "1.00"},
    "NetCo": {"type": "tiered", "tiers": [["200.00", "2.00"]], "above": "4.00"},
}


def _environment_config() -> dict:
    raw_config = os.getenv("PAYLINK_FEE_RULES_JSON")
    if not raw_config:
        return {}
    try:
        config = json.loads(raw_config)
    except json.JSONDecodeError as exc:
        raise ValueError("PAYLINK_FEE_RULES_JSON must contain valid JSON") from exc
    if not isinstance(config, dict):
        raise TypeError("PAYLINK_FEE_RULES_JSON must be a JSON object")
    for biller, rule in config.items():
        if not isinstance(biller, str) or not isinstance(rule, dict):
            raise TypeError("Each fee rule must map a biller name to an object")
        rule_from_config(rule)
    return config


def today_cairo(tz: str = "Africa/Cairo") -> date:
    return datetime.now(ZoneInfo(tz)).date()

class FeeCalculator:
    """Reads rules at call time, so an admin can change them without redeploy (US-42)."""

    def __init__(self, config: dict | None = None,
                 commission_rate: Decimal = Decimal("0.40")):
        if config is None:
            self._config = dict(DEFAULT_CONFIG)
            self._config.update(_environment_config())
        else:
            self._config = dict(config)
        self._promotion: Promotion | None = None
        self.commission_rate = commission_rate

    def update_rule(self, biller: str, cfg: dict) -> None:
        rule = rule_from_config(cfg)  # validate first; keep old value on error
        if cfg["type"] == "fixed" and rule.amount < 0:
            raise ValueError("fee cannot be negative")
        self._config[biller] = cfg

    def set_promotion(self, promo: Promotion | None) -> None:
        self._promotion = promo

    def calculate(self, biller: str, bill: Decimal, on: date | None = None) -> Decimal:
        on = on or today_cairo()
        if self._promotion and self._promotion.applies(biller, on):
            return Decimal("0.00")
        return rule_from_config(self._config[biller]).fee(bill)

    def total(self, biller: str, bill: Decimal, on: date | None = None) -> Decimal:
        return money(bill + self.calculate(biller, bill, on))

    def commission(self, fee_charged: Decimal) -> Decimal:
        """40% of the fee actually charged (0.00 under promotion)."""
        return money(fee_charged * self.commission_rate)
