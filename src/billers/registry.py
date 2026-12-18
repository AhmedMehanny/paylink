from collections.abc import Callable
from functools import lru_cache

from src.billers.aquaco import AquaCoGateway
from src.billers.electroco import ElectroCoGateway
from src.billers.gateway import BillerGateway
from src.billers.topupnet import TopUpNetGateway

_FACTORIES = {
    "ElectroCo": ElectroCoGateway.from_env,
    "AquaCo": AquaCoGateway.from_env,
    "TopUpNet": TopUpNetGateway.from_env,
}


def get_biller_names() -> tuple[str, ...]:
    return tuple(_FACTORIES)


def register_gateway(
    biller: str, factory: Callable[[], BillerGateway]
) -> None:
    if not biller or biller.strip() != biller:
        raise ValueError("biller must be a non-empty, trimmed name")
    if not callable(factory):
        raise TypeError("gateway factory must be callable")
    if biller in _FACTORIES:
        raise ValueError(f"biller already registered: {biller}")
    _FACTORIES[biller] = factory
    get_gateway.cache_clear()


@lru_cache
def get_gateway(biller: str) -> BillerGateway:
    return _FACTORIES[biller]()
