"""Helpers for money amounts.

Amounts are Decimal values in a single currency. The library never uses float
for money, because float cannot hold most cent values exactly.

Every amount that enters the library passes through to_decimal. Every amount
that leaves a calculation passes through round_to_cents. Between the two,
calculations keep full precision.
"""

from collections.abc import Iterable
from decimal import ROUND_HALF_UP, Decimal

CENT = Decimal("0.01")
ZERO = Decimal("0.00")
HUNDRED = Decimal("100")


def round_to_cents(amount: Decimal) -> Decimal:
    """Round to whole cents. Halves round away from zero, as on paper invoices.

    Args:
        amount: Any Decimal.

    Returns:
        The amount with exactly two decimals.
    """
    return amount.quantize(CENT, rounding=ROUND_HALF_UP)


def to_decimal(value: object, field: str) -> Decimal:
    """Return value as a Decimal. Accept Decimal or int, reject anything else.

    Floats are rejected because Decimal(0.1) is not 0.1.

    Args:
        value: The amount to convert.
        field: The name of the field, used in the error message.

    Raises:
        TypeError: If value is a float, a bool, a string or any other type.
    """
    if isinstance(value, bool) or not isinstance(value, (Decimal, int)):
        raise TypeError(f"{field} must be a Decimal or int, got {type(value).__name__}")
    return Decimal(value)


def to_non_negative(value: object, field: str) -> Decimal:
    """Return value as a Decimal that is zero or more.

    Raises:
        TypeError: If value is not a Decimal or int.
        ValueError: If value is below zero.
    """
    amount = to_decimal(value, field)
    if amount < 0:
        raise ValueError(f"{field} must not be negative")
    return amount


def to_positive(value: object, field: str) -> Decimal:
    """Return value as a Decimal that is above zero.

    Raises:
        TypeError: If value is not a Decimal or int.
        ValueError: If value is zero or below.
    """
    amount = to_decimal(value, field)
    if amount <= 0:
        raise ValueError(f"{field} must be positive")
    return amount


def sum_amounts(amounts: Iterable[Decimal]) -> Decimal:
    """Add amounts. An empty sequence gives 0.00, not the int 0."""
    return sum(amounts, ZERO)


def format_amount(amount: Decimal) -> str:
    """Format an amount with two decimals and thousands separators, for example 1,234.50."""
    return f"{round_to_cents(amount):,.2f}"
