class SettlementAlreadyExistsError(Exception):
    """Raised when a biller settlement was already uploaded for a date."""


class InvalidSettlementError(Exception):
    """Raised when settlement rows are invalid or duplicated."""
