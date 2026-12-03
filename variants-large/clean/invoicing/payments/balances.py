"""Balances: how much of an invoice is still to pay.

open_amount and is_open are the one rule for "still to pay". The ledger, the
reports and the reminders all call them.
"""

from decimal import Decimal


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
