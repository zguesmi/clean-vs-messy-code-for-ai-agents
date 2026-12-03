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

    The used days run from the start of the period up to the day of the
    change, without that day.
    """
    return days_between(period_start, on)


def unused_amount(price: Decimal, period_start: date, period_end: date, on: date) -> Decimal:
    """Return the part of a period price that covers the unused days, rounded to cents.

    The amount is the price times the unused days over the days of the period.

    Args:
        price: The price of the whole period.
        period_start: The first day of the period.
        period_end: The last day of the period.
        on: The day of the change, inside the period.
    """
    period_days = days_between(period_start, period_end) + 1
    unused_days = period_days - days_used(period_start, on)
    return round_to_cents(price * unused_days / period_days)
