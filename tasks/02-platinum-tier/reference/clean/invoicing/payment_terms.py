"""Payment terms: when an invoice is due and what paying late costs."""

import math
from datetime import date, timedelta
from decimal import Decimal

from invoicing.customer import Customer, CustomerTier
from invoicing.money import ZERO, round_to_cents

# Days the customer has to pay, counted from the issue date.
PAYMENT_TERMS_DAYS = {
    CustomerTier.STANDARD: 30,
    CustomerTier.SILVER: 45,
    CustomerTier.GOLD: 60,
    CustomerTier.PLATINUM: 90,
}

# Late fee: this share of the invoice total for every started period overdue.
LATE_FEE_RATE = Decimal("0.015")
LATE_FEE_PERIOD_DAYS = 30


def payment_terms_days(customer: Customer | None) -> int:
    """Return the days a customer has to pay. No customer gets standard terms."""
    tier = customer.tier if customer else CustomerTier.STANDARD
    return PAYMENT_TERMS_DAYS[tier]


def due_date(issue_date: date, customer: Customer | None) -> date:
    return issue_date + timedelta(days=payment_terms_days(customer))


def late_fee(total: Decimal, due: date, paid_on: date) -> Decimal:
    """Return the late fee on total when paid on paid_on, rounded to cents.

    Paying on the due date or earlier costs nothing. Each started period of
    LATE_FEE_PERIOD_DAYS after the due date adds LATE_FEE_RATE of the total.
    """
    days_late = (paid_on - due).days
    if days_late <= 0:
        return ZERO
    started_periods = math.ceil(days_late / LATE_FEE_PERIOD_DAYS)
    return round_to_cents(total * LATE_FEE_RATE * started_periods)
