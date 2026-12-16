"""The customer statement: what happened on one customer's account in a period."""

from collections.abc import Iterable
from dataclasses import dataclass
from datetime import date
from decimal import Decimal

from invoicing.core.dates import ReportPeriod, month_period
from invoicing.core.errors import PaymentError
from invoicing.core.money import ZERO, sum_amounts
from invoicing.customers.credit_limit import CreditCheck, CreditReview, credit_check, credit_limit_for, review_credit_limit
from invoicing.customers.customer import Customer
from invoicing.invoices.payment_terms import payment_terms_days
from invoicing.payments.balances import credit_utilization, is_open, is_overdue
from invoicing.payments.dunning import Reminder, send_reminders
from invoicing.payments.ledger import Ledger
from invoicing.reporting.aging import LedgerFinding, ledger_findings
from invoicing.reporting.revenue import RevenueReport, revenue_report

INVOICE = "invoice"
CREDIT_NOTE = "credit note"
PAYMENT = "payment"

# Entries of one day are listed in this order.
_KIND_ORDER = {INVOICE: 0, CREDIT_NOTE: 1, PAYMENT: 2}


@dataclass(frozen=True)
class StatementEntry:
    """One document on the account. amount is positive for an invoice and negative for money back."""

    day: date
    kind: str
    reference: str
    amount: Decimal
    balance: Decimal


@dataclass(frozen=True)
class OpenItem:
    """An invoice that still has money to pay at the end of the statement."""

    invoice_number: str
    due_date: date
    open_amount: Decimal


@dataclass(frozen=True)
class Statement:
    """The account of one customer from start to end, both days included.

    closing_balance is the opening balance plus every entry. Small amounts
    that are left on invoices count in full.
    """

    customer_id: str
    start: date
    end: date
    opening_balance: Decimal
    entries: tuple[StatementEntry, ...]
    closing_balance: Decimal
    open_items: tuple[OpenItem, ...]


def customer_statement(ledger: Ledger, customer_id: str, start: date, end: date) -> Statement:
    """Return the statement of a customer for a period.

    Raises:
        PaymentError: If the ledger holds nothing of the customer.
        ValueError: If end is before start.
    """
    period = ReportPeriod(start, end)
    if not ledger.knows_customer(customer_id):
        raise PaymentError(f"ledger has nothing of customer {customer_id}")
    opening = ledger.balance(customer_id, period.day_before)
    entries = _entries(ledger, customer_id, period, opening)
    return Statement(
        customer_id,
        period.start,
        period.end,
        opening,
        entries,
        ledger.balance(customer_id, period.end),
        _open_items(ledger, customer_id, period.end),
    )


def _entries(ledger: Ledger, customer_id: str, period: ReportPeriod, opening: Decimal) -> tuple[StatementEntry, ...]:
    raw = [(i.issue_date, INVOICE, i.number, i.total) for i in ledger.invoices(customer_id)]
    raw += [(n.issue_date, CREDIT_NOTE, n.number, -n.total) for n in ledger.credit_notes(customer_id)]
    raw += [(p.received_on, PAYMENT, p.reference, -p.amount) for p in ledger.payments(customer_id)]
    in_period = sorted((item for item in raw if period.contains(item[0])), key=lambda item: (item[0], _KIND_ORDER[item[1]]))
    entries = []
    balance = opening
    for day, kind, reference, amount in in_period:
        balance += amount
        entries.append(StatementEntry(day, kind, reference, amount, balance))
    return tuple(entries)


def _open_items(ledger: Ledger, customer_id: str, on: date) -> tuple[OpenItem, ...]:
    items = []
    for invoice in ledger.invoices(customer_id, on):
        amount = ledger.open_amount(invoice.number, on)
        if is_open(amount):
            items.append(OpenItem(invoice.number, invoice.due_date, amount))
    return tuple(items)


@dataclass(frozen=True)
class AccountSummary:
    """The state of one customer's account on a day.

    balance is what the customer owes, negative with credit. open_total is the
    open amount of all open invoices, and overdue_total the part of it past the
    due date. oldest_open_days is how many days the oldest open invoice has been
    open, counted from its issue date, or None without open invoices.
    average_days_to_pay is None until the customer settled an invoice.
    credit_utilization is the open total as a fraction of the credit limit of
    the customer, or None when the customer is unknown to the ledger as an invoice
    holder or the limit is zero.
    """

    customer_id: str
    on: date
    balance: Decimal
    open_total: Decimal
    overdue_total: Decimal
    unapplied_credit: Decimal
    oldest_open_days: int | None
    last_payment_on: date | None
    average_days_to_pay: Decimal | None
    credit_utilization: Decimal | None


def account_summary(ledger: Ledger, customer_id: str, on: date) -> AccountSummary:
    """Return the account of a customer as the books stood on a day.

    Raises:
        PaymentError: If the ledger holds nothing of the customer.
    """
    if not ledger.knows_customer(customer_id):
        raise PaymentError(f"ledger has nothing of customer {customer_id}")
    open_invoices = ledger.open_invoices(customer_id, on)
    open_amounts = {invoice.number: ledger.open_amount(invoice.number, on) for invoice in open_invoices}
    overdue = [invoice for invoice in open_invoices if is_overdue(invoice.due_date, on, open_amounts[invoice.number])]
    payments = [payment.received_on for payment in ledger.payments(customer_id) if payment.received_on <= on]
    return AccountSummary(
        customer_id,
        on,
        ledger.balance(customer_id, on),
        sum_amounts(open_amounts.values()),
        sum_amounts(open_amounts[invoice.number] for invoice in overdue),
        ledger.unapplied_credit(customer_id),
        max((on - invoice.issue_date).days for invoice in open_invoices) if open_invoices else None,
        max(payments) if payments else None,
        ledger.average_days_to_pay(customer_id),
        _utilization(ledger, customer_id, sum_amounts(open_amounts.values())),
    )


def _utilization(ledger: Ledger, customer_id: str, open_total: Decimal) -> Decimal | None:
    invoices = ledger.invoices(customer_id)
    if not invoices:
        return None
    return credit_utilization(open_total, credit_limit_for(invoices[0].customer))


def credit_review(ledger: Ledger, customer: Customer, on: date) -> CreditReview:
    """Suggest a credit limit for a customer from the payment history in the ledger.

    The history is the invoices that are settled, how long they took, and
    what is overdue on the day.

    Raises:
        PaymentError: If the ledger holds nothing of the customer.
    """
    summary = account_summary(ledger, customer.customer_id, on)
    settled = sum(1 for invoice in ledger.invoices(customer.customer_id, on) if ledger.days_to_pay(invoice.number) is not None)
    return review_credit_limit(
        customer,
        settled_invoices=settled,
        average_days_to_pay=summary.average_days_to_pay,
        overdue_total=summary.overdue_total,
        payment_terms_days=payment_terms_days(customer),
    )


def statement_run(ledger: Ledger, start: date, end: date, *, only_with_activity: bool = True) -> tuple[Statement, ...]:
    """Return the statement of every customer of the ledger for a period, sorted by customer ID.

    Customers who only have a credit note or a payment have no invoice, so
    they are not in customer_ids and get no statement. With only_with_activity,
    customers without an entry in the period and without a balance at its end
    are left out, so a monthly run does not send empty statements.

    Raises:
        ValueError: If end is before start.
    """
    statements = [customer_statement(ledger, customer_id, start, end) for customer_id in ledger.customer_ids()]
    if not only_with_activity:
        return tuple(statements)
    return tuple(statement for statement in statements if statement.entries or statement.closing_balance)


@dataclass(frozen=True)
class MonthEnd:
    """What closing a month did: the statements made, the reminders sent, the revenue and what looked wrong."""

    period: ReportPeriod
    statements: tuple[Statement, ...]
    reminders: tuple[Reminder, ...]
    revenue: RevenueReport
    findings: tuple[LedgerFinding, ...]


def close_month(ledger: Ledger, year: int, month: int) -> MonthEnd:
    """Close the books for a calendar month and return what the close produced.

    The steps are: make the statements of customers with activity or a
    balance, send the reminders that are due on the last day and record them
    as sent, work out the revenue, look for findings, and close the books
    through the last day so nothing can be recorded in the month any more.

    Raises:
        ValueError: If month is outside 1 to 12.
        PaymentError: If the books are closed past the last day of the month already.
    """
    period = month_period(year, month)
    statements = statement_run(ledger, period.start, period.end)
    reminders = send_reminders(ledger, period.end)
    revenue = revenue_report(ledger, period.start, period.end)
    findings = ledger_findings(ledger, period.end)
    ledger.close_period(period.end)
    return MonthEnd(period, statements, reminders, revenue, findings)


def credit_exposure(ledger: Ledger, customer: Customer, on: date, orders: Iterable = ()) -> CreditCheck:
    """Return how much of the credit limit of a customer is used on a day, by invoices and orders together.

    The exposure is what the customer owes on open invoices plus the price
    of goods on the given orders that no invoice has billed yet, shipped or
    not. Orders of other customers are ignored. The order price is before
    discounts and tax. Nothing is requested: the check's requested amount is zero.
    """
    owed = ledger.balance(customer.customer_id, on) if ledger.knows_customer(customer.customer_id) else ZERO
    unbilled = sum_amounts(order.billing_progress().to_bill for order in orders if order.customer.customer_id == customer.customer_id)
    return credit_check(customer, ZERO, max(owed, ZERO) + unbilled)
