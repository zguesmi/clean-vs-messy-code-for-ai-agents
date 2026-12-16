"""Proration: splitting the price of a billing period by days.

days_used is the one place that counts used days. Cancel, pause, plan change
and deferred revenue all go through unused_amount, which calls it.
"""

from datetime import date
from decimal import Decimal

from invoicing.core.dates import days_between
from invoicing.core.money import round_to_cents


def days_used(period_start: date, on: date) -> int:
    """Return the days of a billing period that are used up on a day.

    The used days run from the start of the period up to and including the
    day of the change.
    """
    return days_between(period_start, on) + 1


def period_days(period_start: date, period_end: date) -> int:
    """Return the days of a billing period, both ends included."""
    return days_between(period_start, period_end) + 1


def unused_days(period_start: date, period_end: date, on: date) -> int:
    """Return the days of a billing period that are not used up on a day: the days of the period less the used days."""
    return period_days(period_start, period_end) - days_used(period_start, on)


def unused_amount(price: Decimal, period_start: date, period_end: date, on: date) -> Decimal:
    """Return the part of a period price that covers the unused days, rounded to cents.

    The amount is the price times the unused days over the days of the period.

    Args:
        price: The price of the whole period.
        period_start: The first day of the period.
        period_end: The last day of the period.
        on: The day of the change, inside the period.
    """
    total_days = period_days(period_start, period_end)
    return round_to_cents(price * unused_days(period_start, period_end, on) / total_days)


def used_amount(price: Decimal, period_start: date, period_end: date, on: date) -> Decimal:
    """Return the part of a period price that covers the used days: the price less the unused amount.

    Revenue is earned in this amount. The arguments are those of unused_amount.
    """
    return price - unused_amount(price, period_start, period_end, on)


def daily_rate(price: Decimal, period_start: date, period_end: date) -> Decimal:
    """Return what one day of a billing period costs, rounded to cents.

    It is for information, such as a price list that shows "about 1.03 a
    day". Money that changes hands for part of a period uses unused_amount,
    which does not round every day.
    """
    return round_to_cents(price / period_days(period_start, period_end))
