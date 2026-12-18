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


@lru_cache
def get_gateway(biller: str) -> BillerGateway:
    return _FACTORIES[biller]()