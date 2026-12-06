from decimal import Decimal, InvalidOperation


def to_decimal(value: str | int | Decimal) -> Decimal:
    """Convert a value to Decimal safely."""
    try:
        amount = Decimal(str(value))
    except (InvalidOperation, ValueError):
        raise ValueError("Invalid monetary amount")

    if not amount.is_finite():
        raise ValueError("Amount must be a finite number")

    return amount


def validate_positive_amount(amount: Decimal) -> Decimal:
    """Ensure that a monetary amount is greater than zero."""
    if amount <= Decimal("0"):
        raise ValueError("Amount must be greater than zero")

    return amount