from abc import ABC, abstractmethod
from dataclasses import dataclass
from decimal import Decimal
from enum import Enum



class BillerTimeoutError(Exception):
    pass


class BillerStatus(str, Enum):
    SUCCESS = "success"
    FAILED = "failed"
    PENDING = "pending"
    NOT_FOUND = "not_found"


@dataclass
class BillerResult:
    status: BillerStatus
    error_code: str | None = None
    message: str | None = None


class BillerGateway(ABC):
    """Contract with the biller. Must be idempotent on external_reference."""

    @abstractmethod
    def send(
        self, external_reference: str, subscriber_number: str, amount: Decimal
    ) -> BillerResult: ...

    @abstractmethod
    def get_status(self, external_reference: str) -> BillerResult: ...


class FakeBillerGateway(BillerGateway):
    """In-memory biller for dev and tests.

    outcome: "success" | "fail" | "pending" | "timeout"
    processed_on_timeout: on a timeout, did the biller actually process it?
    """

    def __init__(self, outcome: str = "success", processed_on_timeout: bool = True):
        self.outcome = outcome
        self.processed_on_timeout = processed_on_timeout
        self.records: dict[str, BillerResult] = {}
        self.send_calls = 0

    def send(self, external_reference, subscriber_number, amount) -> BillerResult:
        self.send_calls += 1

        if external_reference in self.records:  # biller-side idempotency
            return self.records[external_reference]

        if self.outcome == "timeout":
            if self.processed_on_timeout:
                self.records[external_reference] = BillerResult(BillerStatus.SUCCESS)
            raise BillerTimeoutError("Biller did not respond in time")

        if self.outcome == "fail":
            result = BillerResult(
                BillerStatus.FAILED, "BILLER_REJECTED", "Invalid subscriber number"
            )
        elif self.outcome == "pending":
            result = BillerResult(BillerStatus.PENDING)
        else:
            result = BillerResult(BillerStatus.SUCCESS)

        self.records[external_reference] = result
        return result

    def get_status(self, external_reference) -> BillerResult:
        return self.records.get(
            external_reference, BillerResult(BillerStatus.NOT_FOUND)
        )
