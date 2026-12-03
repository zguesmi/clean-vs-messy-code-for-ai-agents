"""Late fees: what paying an invoice after its due date costs."""

import math
from datetime import date
from decimal import Decimal

from invoicing.core.dates import days_between
from invoicing.core.money import ZERO, round_to_cents

# Late fee: this share of the invoice total for every started period overdue.
LATE_FEE_RATE = Decimal("0.015")
LATE_FEE_PERIOD_DAYS = 30


def late_fee(total: Decimal, due: date, paid_on: date) -> Decimal:
    """Return the late fee on total when paid on paid_on, rounded to cents.

    Paying on the due date or earlier costs nothing. Each started period of
    LATE_FEE_PERIOD_DAYS after the due date adds LATE_FEE_RATE of the total.
    """
    days_late = days_between(due, paid_on)
    if days_late <= 0:
        return ZERO
    started_periods = math.ceil(days_late / LATE_FEE_PERIOD_DAYS)
    return round_to_cents(total * LATE_FEE_RATE * started_periods)
