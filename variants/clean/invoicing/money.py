"""Helpers for money amounts.

Amounts are Decimal values in a single currency. The library never uses float
for money, because float cannot hold most cent values exactly.
"""

from decimal import ROUND_HALF_UP, Decimal

CENT = Decimal("0.01")
ZERO = Decimal("0.00")


def round_to_cents(amount: Decimal) -> Decimal:
    """Round to whole cents. Halves round away from zero, as on paper invoices."""
    return amount.quantize(CENT, rounding=ROUND_HALF_UP)


def to_decimal(value: object, field: str) -> Decimal:
    """Return value as a Decimal. Accept Decimal or int, reject anything else.

    Floats are rejected because Decimal(0.1) is not 0.1.
    """
    if isinstance(value, bool) or not isinstance(value, (Decimal, int)):
        raise TypeError(f"{field} must be a Decimal or int, got {type(value).__name__}")
    return Decimal(value)


def format_amount(amount: Decimal) -> str:
    """Format an amount with two decimals and thousands separators, for example 1,234.50."""
    return f"{round_to_cents(amount):,.2f}"
