"""Helpers for money amounts.

Amounts are Decimal values in a single currency. The library never uses float
for money, because float cannot hold most cent values exactly.

Every amount that enters the library passes through to_decimal. Every amount
that leaves a calculation passes through round_to_cents. Between the two,
calculations keep full precision.
"""

import re
from collections.abc import Iterable, Sequence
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


def percent_of(amount: Decimal, percent: Decimal) -> Decimal:
    """Return a percentage of an amount, rounded to cents: 5 percent of 19.99 is 1.00."""
    return round_to_cents(amount * percent / HUNDRED)


def percent_rate(part: Decimal, whole: Decimal) -> Decimal:
    """Return part as a percentage of whole, rounded to two decimals: 5 of 40 is 12.50.

    Raise ValueError if whole is not above zero.
    """
    if whole <= 0:
        raise ValueError("whole must be positive")
    return round_to_cents(part * HUNDRED / whole)


def split_amount(amount: Decimal, parts: int) -> tuple[Decimal, ...]:
    """Split an amount into parts that differ by at most one cent and add up to the amount.

    The parts at the front get the leftover cents. Splitting 100.00 in three
    gives 33.34, 33.33 and 33.33.

    Raises:
        ValueError: If parts is below one or amount is negative.
    """
    if parts < 1:
        raise ValueError("parts must be at least 1")
    return allocate_amount(amount, [1] * parts)


def allocate_amount(amount: Decimal, weights: Sequence[Decimal | int]) -> tuple[Decimal, ...]:
    """Share an amount out in proportion to weights, in whole cents.

    Each share is rounded down to a cent first. The cents that are left go,
    one each, to the shares with the largest fraction of a cent lost. On a
    tie the earlier share wins. The shares always add up to the amount.

    Raises:
        ValueError: If amount is negative, a weight is negative, or the weights add up to zero.
    """
    if amount < 0:
        raise ValueError("amount must not be negative")
    if any(weight < 0 for weight in weights):
        raise ValueError("weights must not be negative")
    total_weight = sum(Decimal(weight) for weight in weights)
    if total_weight <= 0:
        raise ValueError("weights must add up to more than zero")
    cents = int(round_to_cents(amount) / CENT)
    exact = [Decimal(cents) * Decimal(weight) / total_weight for weight in weights]
    shares = [int(value) for value in exact]
    by_lost_fraction = sorted(range(len(shares)), key=lambda index: (shares[index] - exact[index], index))
    for index in by_lost_fraction[: cents - sum(shares)]:
        shares[index] += 1
    return tuple(Decimal(share) * CENT for share in shares)


_PLAIN_NUMBER = re.compile(r"-?\d+(\.\d+)?")
_GROUPED_NUMBER = re.compile(r"-?\d{1,3}(,\d{3})+(\.\d+)?")


def parse_amount(text: str) -> Decimal:
    """Read an amount from text such as "12.50" or "1,234.50".

    Commas may only group thousands. A dot is the decimal mark.

    Raises:
        TypeError: If text is not a string.
        ValueError: If text is not a plain or grouped number.
    """
    if not isinstance(text, str):
        raise TypeError(f"amount must be text, got {type(text).__name__}")
    stripped = text.strip()
    if not (_PLAIN_NUMBER.fullmatch(stripped) or _GROUPED_NUMBER.fullmatch(stripped)):
        raise ValueError(f"not an amount: {text!r}")
    return Decimal(stripped.replace(",", ""))


def average_amount(amounts: Sequence[Decimal]) -> Decimal:
    """Return the average of amounts, rounded to cents. An empty sequence gives 0.00."""
    if not amounts:
        return ZERO
    return round_to_cents(sum(amounts, ZERO) / len(amounts))


def median_amount(amounts: Sequence[Decimal]) -> Decimal:
    """Return the median of amounts, rounded to cents. With an even count it is the mean of the middle two.

    An empty sequence gives 0.00.
    """
    if not amounts:
        return ZERO
    ordered = sorted(amounts)
    middle = len(ordered) // 2
    if len(ordered) % 2:
        return round_to_cents(ordered[middle])
    return round_to_cents((ordered[middle - 1] + ordered[middle]) / 2)


# How each language writes 1234.50: the group separator and the decimal mark.
NUMBER_FORMATS = {
    "en": (",", "."),
    "de": (".", ","),
    "fr": ("\u202f", ","),
    "nl": (".", ","),
    "ch": ("\u2019", "."),
}


def format_amount_for(amount: Decimal, language: str) -> str:
    """Format an amount the way a language writes numbers: 1,234.50 in English and 1.234,50 in German.

    French uses a narrow no-break space between thousands. Swiss German uses an apostrophe.

    Raises:
        ValueError: If the language is not "en", "de", "fr", "nl" or "ch".
    """
    try:
        group, mark = NUMBER_FORMATS[language.strip().lower()]
    except KeyError:
        raise ValueError(f"unknown language {language!r}, expected one of {', '.join(NUMBER_FORMATS)}") from None
    return format_amount(amount).replace(",", "\0").replace(".", mark).replace("\0", group)


def round_to_step(amount: Decimal, step: Decimal) -> Decimal:
    """Round an amount to the nearest multiple of a step, halves away from zero.

    Cash payments in some countries have no small coins: 0.05 is the step in
    Switzerland. The result has the number of decimals of the step.

    Raises:
        ValueError: If step is not above zero.
    """
    if step <= 0:
        raise ValueError("step must be positive")
    multiples = (amount / step).quantize(Decimal("1"), rounding=ROUND_HALF_UP)
    return (multiples * step).quantize(step, rounding=ROUND_HALF_UP) if step.as_tuple().exponent < 0 else multiples * step


# The symbol of each currency the library formats, and whether languages put it before or after the amount.
CURRENCY_SYMBOLS = {"EUR": "\u20ac", "USD": "$", "GBP": "\u00a3", "CHF": "CHF"}
_SYMBOL_BEFORE = {"en"}


def format_money(amount: Decimal, currency: str = "EUR", language: str = "en") -> str:
    """Format an amount with its currency the way a language writes it: "\u20ac1,234.50" in English and "1.234,50 \u20ac" in German.

    English puts the symbol in front. The other languages put it after the
    amount, with a space.

    Raises:
        ValueError: If the currency or the language is not known.
    """
    try:
        symbol = CURRENCY_SYMBOLS[currency.strip().upper()]
    except KeyError:
        raise ValueError(f"unknown currency {currency!r}, expected one of {', '.join(CURRENCY_SYMBOLS)}") from None
    number = format_amount_for(amount, language)
    if language.strip().lower() in _SYMBOL_BEFORE:
        return f"{symbol}{number}"
    return f"{number} {symbol}"


def format_percent(rate: Decimal) -> str:
    """Format a fraction as a percentage without trailing zeros: 0.19 is "19%" and 0.0725 is "7.25%"."""
    return f"{(rate * HUNDRED).normalize():f}%"
