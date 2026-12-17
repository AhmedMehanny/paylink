"""Picks the adapter for a biller.

Also guards against answers that the adapters report as FAILED although the
payment may have gone through. Remove the guards once src/billers handles them.
"""
from functools import lru_cache

from src.billers.aquaco import AquaCoGateway
from src.billers.electroco import ElectroCoGateway
from src.billers.gateway import (
    BillerGateway,
    BillerResult,
    BillerStatus,
    BillerTimeoutError,
)
from src.billers.topupnet import TopUpNetGateway

_INCONCLUSIVE = (408, 409, 429)


class _SafeElectroCo(ElectroCoGateway):
    def _request(self, method, path, payload=None):
        response = super()._request(method, path, payload)
        if response.status_code in _INCONCLUSIVE:
            raise BillerTimeoutError(f"ElectroCo answered {response.status_code}")
        return response

    def get_status(self, external_reference):
        result = super().get_status(external_reference)
        # FAILED here means the query was refused (e.g. 401), not the payment.
        if result.status == BillerStatus.FAILED:
            return BillerResult(BillerStatus.PENDING, message=result.message)
        return result


class _SafeTopUpNet(TopUpNetGateway):
    def send(self, external_reference, subscriber_number, amount):
        result = super().send(external_reference, subscriber_number, amount)
        if result.error_code in {str(code) for code in _INCONCLUSIVE}:
            return BillerResult(BillerStatus.PENDING, message=result.message)
        return result


_FACTORIES = {
    "ElectroCo": _SafeElectroCo.from_env,
    "AquaCo": AquaCoGateway.from_env,
    "TopUpNet": _SafeTopUpNet.from_env,
}


@lru_cache
def get_gateway(biller: str) -> BillerGateway:
    return _FACTORIES[biller]()
