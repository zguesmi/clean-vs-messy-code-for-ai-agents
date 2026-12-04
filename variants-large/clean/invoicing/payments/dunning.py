"""Dunning: reminders for invoices that are overdue and still open."""

from dataclasses import dataclass
from collections.abc import Iterable
from datetime import date, timedelta
from decimal import Decimal

from invoicing.core.dates import days_between
from invoicing.core.money import sum_amounts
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


def reminders_due(ledger: Ledger, on: date, *, skip_sent: bool = False) -> tuple[Reminder, ...]:
    """Return a reminder for every invoice that is overdue and still open on a day.

    Invoices come oldest first. The open amount is as the books stood on that
    day. Disputed invoices and invoices with a payment plan that is not behind get no reminder. With skip_sent, an invoice gets a
    reminder only when its level is above the highest level sent before.
    """
    reminders = []
    for invoice in ledger.invoices(on=on):
        amount = ledger.open_amount(invoice.number, on)
        level = dunning_level(invoice, on)
        if skip_sent and level <= ledger.last_reminder_level(invoice.number):
            continue
        if level and is_open(amount) and not ledger.is_disputed(invoice.number) and not ledger.has_plan_in_good_standing(invoice.number, on):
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


def reminder_schedule(invoice: Invoice) -> tuple[tuple[int, date], ...]:
    """Return the day each dunning level starts for an invoice, lowest level first.

    Level 1 starts the day after the due date.
    """
    return tuple(
        (level, invoice.due_date + timedelta(days=threshold))
        for threshold, level in sorted(LEVEL_THRESHOLDS, key=lambda item: item[1])
    )


def total_fees(reminders: Iterable[Reminder]) -> Decimal:
    """Return the fees of a list of reminders added up."""
    return sum_amounts(reminder.fee for reminder in reminders)


def collections_candidates(
    ledger: Ledger, on: date, *, minimum_days: int = 60, minimum_amount: Decimal = Decimal("50.00")
) -> tuple[Invoice, ...]:
    """Return the invoices to hand to collections on a day.

    An invoice qualifies when it is not disputed, has been overdue for at
    least minimum_days, and has at least minimum_amount open. Smaller amounts
    cost more to collect than they bring.
    """
    return tuple(
        invoice
        for invoice in ledger.open_invoices(on=on)
        if not ledger.is_disputed(invoice.number)
        and days_overdue(invoice, on) >= minimum_days
        and ledger.open_amount(invoice.number, on) >= minimum_amount
    )
