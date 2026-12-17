class SettlementAlreadyExistsError(Exception):
    """Raised when a biller settlement was already uploaded for a date."""


class InvalidSettlementError(Exception):
    """Raised when settlement rows are invalid or duplicated."""


class SettlementNotFoundError(Exception):
    """Raised when a requested settlement report does not exist."""


class ReconciliationItemNotFoundError(Exception):
    """Raised when a requested reconciliation item does not exist."""
