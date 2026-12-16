"""Balances: how much of an invoice is still to pay.

open_amount and is_open are the one rule for "still to pay". The ledger, the
reports and the reminders all call them.
"""

from collections.abc import Sequence
from datetime import date
from decimal import Decimal

from invoicing.core.money import ZERO


def open_amount(invoice_total: Decimal, allocated: Decimal) -> Decimal:
    """Return what is still to pay on an invoice.

    Args:
        invoice_total: The total of the invoice.
        allocated: The payments and credit notes allocated to the invoice.
    """
    return invoice_total - allocated


# An invoice with less than this left to pay counts as paid. The amount stays in the balance.
SMALLEST_OPEN_AMOUNT = Decimal("1.00")


def is_open(amount: Decimal) -> bool:
    """Return True if an invoice with this open amount still has money to pay.

    An invoice is open while its open amount is at least SMALLEST_OPEN_AMOUNT.
    """
    return amount >= SMALLEST_OPEN_AMOUNT


def payment_status(invoice_total: Decimal, amount_open: Decimal) -> str:
    """Return "paid", "partly paid" or "unpaid" for an invoice with this open amount.

    An invoice that has no money to pay is paid, also when its total is zero.
    """
    if not is_open(amount_open):
        return "paid"
    if amount_open < invoice_total:
        return "partly paid"
    return "unpaid"


def paid_fraction(invoice_total: Decimal, amount_open: Decimal) -> Decimal:
    """Return the share of an invoice that is paid, from 0 to 1. An invoice of zero is fully paid."""
    if invoice_total <= 0:
        return Decimal("1")
    return min(max((invoice_total - amount_open) / invoice_total, ZERO), Decimal("1"))


def days_sales_outstanding(open_total: Decimal, revenue: Decimal, days: int) -> Decimal | None:
    """Return how many days of sales are still unpaid, rounded to one decimal.

    Args:
        open_total: Everything customers owe.
        revenue: What was invoiced over the last days days.
        days: The length of the period that revenue covers.

    Returns:
        None when there was no revenue, so the figure has no meaning.
    """
    if revenue <= 0:
        return None
    return (open_total / revenue * days).quantize(Decimal("0.1"))


def weighted_average_age(open_items: Sequence[tuple[Decimal, int]]) -> Decimal | None:
    """Return the average age in days of what is open, weighted by the open amounts, to one decimal.

    Args:
        open_items: Pairs of the open amount and the age in days of each open invoice.

    Returns:
        None when nothing is open.
    """
    total = sum((amount for amount, _ in open_items), ZERO)
    if total <= 0:
        return None
    return (sum((amount * age for amount, age in open_items), ZERO) / total).quantize(Decimal("0.1"))


def collection_effectiveness(
    opening_open: Decimal, billed: Decimal, closing_open: Decimal, closing_current: Decimal
) -> Decimal | None:
    """Return the collection effectiveness index of a period, in percent to one decimal.

    The index compares what was collected with what could have been
    collected. 100 means that everything collectible was collected.

    Args:
        opening_open: What was open when the period started.
        billed: What was invoiced during the period.
        closing_open: What is open when the period ends.
        closing_current: The part of closing_open that is not yet due.

    Returns:
        None when nothing was collectible.
    """
    collectible = opening_open + billed - closing_current
    if collectible <= 0:
        return None
    collected = opening_open + billed - closing_open
    return (collected / collectible * 100).quantize(Decimal("0.1"))


def credit_utilization(open_total: Decimal, limit: Decimal) -> Decimal | None:
    """Return how much of a credit limit is used by what is open, as a fraction to four decimals. None for a limit of zero."""
    if limit <= 0:
        return None
    return (open_total / limit).quantize(Decimal("0.0001"))


def is_overdue(due: date, on: date, amount: Decimal) -> bool:
    """Return True if an invoice with this open amount is past its due date on a day.

    An invoice that has no money to pay is never overdue, however late it
    was paid. The due date itself is not overdue.
    """
    return is_open(amount) and on > due


def payment_delay_days(due: date, paid_on: date) -> int:
    """Return how many days after the due date money arrived. Zero when it arrived on the due date or before."""
    return max((paid_on - due).days, 0)


def days_early(due: date, paid_on: date) -> int:
    """Return how many days before the due date money arrived. Zero when it arrived on the due date or later."""
    return max((due - paid_on).days, 0)
