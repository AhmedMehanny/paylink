class PaymentNotFoundError(Exception):
    pass


class InvalidPaymentTransitionError(Exception):
    pass


class IdempotencyConflictError(Exception):
    """Same Idempotency-Key reused with a different payload."""


class PaymentRejectedError(Exception):
    """Raised by fraud checks / funds checks; carries a machine-readable code."""

    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code
        self.message = message
