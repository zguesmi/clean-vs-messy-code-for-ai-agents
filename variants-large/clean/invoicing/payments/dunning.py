"""Dunning: reminders for invoices that are overdue and still open."""

from dataclasses import dataclass
from datetime import date
from decimal import Decimal

from invoicing.core.dates import days_between
from invoicing.invoices.invoice import Invoice
from invoicing.payments.balances import is_open
from invoicing.payments.ledger import Ledger

# Smallest number of days overdue for each dunning level, highest level first.
LEVEL_THRESHOLDS = ((30, 3), (15, 2), (1, 1))

# Fee charged with the reminder of each level.
REMINDER_FEES = {
    1: Decimal("0.00"),
    2: Decimal("5.00"),
    3: Decimal("10.00"),
}


@dataclass(frozen=True)
class Reminder:
    """A reminder to send for one overdue invoice.

    open_amount is what the customer still owes on the invoice. It does not
    include the fee or a late fee.
    """

    invoice_number: str
    customer_id: str
    level: int
    days_overdue: int
    open_amount: Decimal
    fee: Decimal


def days_overdue(invoice: Invoice, on: date) -> int:
    """Return the days a day is past the due date of an invoice. Zero when it is not overdue."""
    return max(days_between(invoice.due_date, on), 0)


def dunning_level(invoice: Invoice, on: date) -> int:
    """Return the dunning level of an invoice on a day.

    The level is 0 while the invoice is not overdue, 1 from the first day
    overdue, 2 from 15 days and 3 from 30 days.
    """
    overdue = days_overdue(invoice, on)
    for threshold, level in LEVEL_THRESHOLDS:
        if overdue >= threshold:
            return level
    return 0


def reminder_fee(level: int) -> Decimal:
    """Return the fee of a reminder level. Raise ValueError for a level that does not exist."""
    try:
        return REMINDER_FEES[level]
    except KeyError:
        raise ValueError(f"dunning level must be 1, 2 or 3, got {level}") from None


def reminders_due(ledger: Ledger, on: date) -> tuple[Reminder, ...]:
    """Return a reminder for every invoice that is overdue and still open on a day.

    Invoices come oldest first. The open amount is as the books stood on that day.
    """
    reminders = []
    for invoice in ledger.invoices(on=on):
        amount = ledger.open_amount(invoice.number, on)
        level = dunning_level(invoice, on)
        if level and is_open(amount):
            reminders.append(
                Reminder(
                    invoice.number,
                    invoice.customer.customer_id,
                    level,
                    days_overdue(invoice, on),
                    amount,
                    reminder_fee(level),
                )
            )
    return tuple(reminders)
