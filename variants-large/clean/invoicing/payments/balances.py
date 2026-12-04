"""Balances: how much of an invoice is still to pay.

open_amount and is_open are the one rule for "still to pay". The ledger, the
reports and the reminders all call them.
"""

from decimal import Decimal

from invoicing.core.money import ZERO


def open_amount(invoice_total: Decimal, allocated: Decimal) -> Decimal:
    """Return what is still to pay on an invoice.

    Args:
        invoice_total: The total of the invoice.
        allocated: The payments and credit notes allocated to the invoice.
    """
    return invoice_total - allocated


def is_open(amount: Decimal) -> bool:
    """Return True if an invoice with this open amount still has money to pay.

    An invoice is open while its open amount is above zero.
    """
    return amount > 0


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
