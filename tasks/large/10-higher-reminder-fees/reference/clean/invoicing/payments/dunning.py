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
    2: Decimal("7.50"),
    3: Decimal("15.00"),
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


# How each dunning level is sent. The last level goes by registered letter, so there is proof.
REMINDER_CHANNELS = {
    1: "email",
    2: "letter",
    3: "registered letter",
}


@dataclass(frozen=True)
class LevelSummary:
    """The reminders of one dunning level on a day: how many, how much is open on them and their fees."""

    level: int
    reminders: int
    open_amount: Decimal
    fees: Decimal


@dataclass(frozen=True)
class NextReminder:
    """The next level an invoice reaches and the day it reaches it."""

    invoice_number: str
    level: int
    starts_on: date
    days_to_go: int


def reminder_channel(level: int) -> str:
    """Return how a reminder of a level is sent. Raise ValueError for a level that does not exist."""
    try:
        return REMINDER_CHANNELS[level]
    except KeyError:
        raise ValueError(f"dunning level must be 1, 2 or 3, got {level}") from None


def dunning_summary(ledger: Ledger, on: date) -> tuple[LevelSummary, ...]:
    """Return one summary per dunning level, from level 1 to level 3, for the reminders due on a day.

    Levels without reminders are shown with zeros, so the result always has three entries.
    """
    reminders = reminders_due(ledger, on)
    summaries = []
    for level in sorted(REMINDER_FEES):
        selected = [reminder for reminder in reminders if reminder.level == level]
        summaries.append(
            LevelSummary(level, len(selected), sum_amounts(r.open_amount for r in selected), total_fees(selected))
        )
    return tuple(summaries)


def next_reminder(invoice: Invoice, on: date) -> NextReminder | None:
    """Return the next dunning level an invoice reaches after a day, or None when it is at the last level.

    An invoice that is not overdue yet reaches level 1 the day after its due date.
    """
    current = dunning_level(invoice, on)
    for level, starts_on in reminder_schedule(invoice):
        if level > current:
            return NextReminder(invoice.number, level, starts_on, (starts_on - on).days)
    return None


def reminders_to_send(ledger: Ledger, on: date) -> tuple[Reminder, ...]:
    """Return the reminders that should go out on a day: those not sent yet at their level.

    It is reminders_due with skip_sent, in one name. A scheduled job calls
    it every morning and then records each reminder with record_reminder_sent.
    """
    return reminders_due(ledger, on, skip_sent=True)


def send_reminders(ledger: Ledger, on: date) -> tuple[Reminder, ...]:
    """Take the reminders that should go out on a day and record each of them as sent.

    Running it twice on one day returns the reminders only once.
    """
    reminders = reminders_to_send(ledger, on)
    for reminder in reminders:
        ledger.record_reminder_sent(reminder.invoice_number, reminder.level, on)
    return reminders


def upcoming_escalations(ledger: Ledger, on: date, days_ahead: int = 7) -> tuple[NextReminder, ...]:
    """Return the open invoices that reach a higher dunning level within the next days, soonest first.

    Disputed invoices and invoices with a payment plan in good standing are left out.
    Collections staff use it to see what is about to get worse.

    Raises:
        ValueError: If days_ahead is below zero.
    """
    if days_ahead < 0:
        raise ValueError("days_ahead must not be negative")
    found = []
    for invoice in ledger.open_invoices(on=on):
        if ledger.is_disputed(invoice.number) or ledger.has_plan_in_good_standing(invoice.number, on):
            continue
        step = next_reminder(invoice, on)
        if step is not None and step.days_to_go <= days_ahead:
            found.append(step)
    return tuple(sorted(found, key=lambda step: (step.starts_on, step.invoice_number)))


def reminder_history(ledger: Ledger, invoice_number: str) -> tuple[tuple[int, date, Decimal], ...]:
    """Return the reminders sent for an invoice as triples of level, day and the fee of the level, in the order sent."""
    return tuple((level, day, reminder_fee(level)) for level, day in ledger.reminders_sent(invoice_number))


def fees_charged(ledger: Ledger, customer_id: str) -> Decimal:
    """Return the fees of all reminders sent for the invoices of a customer, at the fees of the levels now."""
    return sum_amounts(
        fee for invoice in ledger.invoices(customer_id) for _, _, fee in reminder_history(ledger, invoice.number)
    )


@dataclass(frozen=True)
class ReminderStep:
    """One step of the dunning calendar of an invoice: the level, the first day, the fee and how it is sent."""

    level: int
    starts_on: date
    fee: Decimal
    channel: str


def reminder_calendar(invoice: Invoice) -> tuple[ReminderStep, ...]:
    """Return the whole dunning plan of an invoice, level 1 first.

    It shows what a customer faces if the invoice stays unpaid: each level
    with its first day, its fee and the way it is sent.
    """
    return tuple(
        ReminderStep(level, starts_on, reminder_fee(level), reminder_channel(level)) for level, starts_on in reminder_schedule(invoice)
    )
