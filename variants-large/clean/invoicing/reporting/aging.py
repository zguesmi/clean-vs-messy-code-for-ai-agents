"""The aging report: what customers owe, grouped by how late it is."""

from collections.abc import Iterable
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from enum import Enum

from invoicing.core.dates import ReportPeriod
from invoicing.core.money import ZERO, sum_amounts
from invoicing.core.numbering import counter_of, format_number
from invoicing.payments.balances import collection_effectiveness, is_open, is_overdue, weighted_average_age
from invoicing.payments.dunning import days_overdue
from invoicing.payments.ledger import Ledger


class AgingBucket(Enum):
    """How late an open invoice is, counted in days after its due date."""

    CURRENT = "current"
    DAYS_1_30 = "days_1_30"
    DAYS_31_60 = "days_31_60"
    DAYS_61_90 = "days_61_90"
    OVER_90 = "over_90"


# Highest day count of each bucket, shortest bucket first. Anything later is over 90.
_BUCKET_LIMITS = (
    (0, AgingBucket.CURRENT),
    (30, AgingBucket.DAYS_1_30),
    (60, AgingBucket.DAYS_31_60),
    (90, AgingBucket.DAYS_61_90),
)


def bucket_for(days_late: int) -> AgingBucket:
    """Return the bucket of an invoice that is days_late days past its due date.

    An invoice that is not past its due date counts as current.
    """
    for limit, bucket in _BUCKET_LIMITS:
        if days_late <= limit:
            return bucket
    return AgingBucket.OVER_90


@dataclass(frozen=True)
class AgingRow:
    """What one customer owes, split over the buckets. The total row has an empty customer ID."""

    customer_id: str
    customer_name: str
    current: Decimal = ZERO
    days_1_30: Decimal = ZERO
    days_31_60: Decimal = ZERO
    days_61_90: Decimal = ZERO
    over_90: Decimal = ZERO

    @property
    def total(self) -> Decimal:
        return self.current + self.days_1_30 + self.days_31_60 + self.days_61_90 + self.over_90

    def amount_in(self, bucket: AgingBucket) -> Decimal:
        """Return the amount of one bucket."""
        return getattr(self, bucket.value)


@dataclass(frozen=True)
class AgingReport:
    """What customers owed on one day. rows are sorted by customer ID."""

    on: date
    rows: tuple[AgingRow, ...]
    totals: AgingRow


def aging_report(ledger: Ledger, on: date) -> AgingReport:
    """Return the open amounts of every customer on a day, grouped by days overdue.

    Only invoices issued on or before the day count, with the payments and
    credit notes applied up to that day. Invoices with nothing to pay are left
    out, and so are customers that have none.
    """
    amounts: dict[str, dict[AgingBucket, Decimal]] = {}
    names: dict[str, str] = {}
    for invoice in ledger.invoices(on=on):
        amount = ledger.open_amount(invoice.number, on)
        if not is_open(amount):
            continue
        customer = invoice.customer
        names[customer.customer_id] = customer.name
        buckets = amounts.setdefault(customer.customer_id, {})
        bucket = bucket_for(days_overdue(invoice, on))
        buckets[bucket] = buckets.get(bucket, ZERO) + amount
    rows = tuple(_row(customer_id, names[customer_id], amounts[customer_id]) for customer_id in sorted(amounts))
    return AgingReport(on, rows, _totals_row(rows))


def _row(customer_id: str, name: str, buckets: dict[AgingBucket, Decimal]) -> AgingRow:
    return AgingRow(customer_id, name, **{bucket.value: buckets.get(bucket, ZERO) for bucket in AgingBucket})


def _totals_row(rows: tuple[AgingRow, ...]) -> AgingRow:
    return AgingRow("", "", **{bucket.value: sum_amounts(row.amount_in(bucket) for row in rows) for bucket in AgingBucket})


@dataclass(frozen=True)
class AgingDetail:
    """One open invoice in the aging report, with how late it is."""

    invoice_number: str
    customer_id: str
    due_date: date
    days_overdue: int
    open_amount: Decimal
    bucket: AgingBucket


def aging_detail(ledger: Ledger, on: date) -> tuple[AgingDetail, ...]:
    """Return every open invoice of a day, the most overdue first.

    These are the invoices behind the rows of aging_report. Invoices that
    are equally late are sorted by invoice number.
    """
    details = []
    for invoice in ledger.invoices(on=on):
        amount = ledger.open_amount(invoice.number, on)
        if is_open(amount):
            late = days_overdue(invoice, on)
            details.append(
                AgingDetail(invoice.number, invoice.customer.customer_id, invoice.due_date, late, amount, bucket_for(late))
            )
    return tuple(sorted(details, key=lambda detail: (-detail.days_overdue, detail.invoice_number)))


def overdue_total(report: AgingReport) -> Decimal:
    """Return what is open and past its due date: the total without the current bucket."""
    return report.totals.total - report.totals.current


def overdue_share(report: AgingReport) -> Decimal | None:
    """Return the overdue part of everything open, as a fraction rounded to four decimals.

    Returns None when nothing is open.
    """
    if report.totals.total <= 0:
        return None
    return (overdue_total(report) / report.totals.total).quantize(Decimal("0.0001"))


def customers_at_risk(report: AgingReport, minimum_overdue: Decimal = Decimal("1000.00")) -> tuple[AgingRow, ...]:
    """Return the customers with at least minimum_overdue more than 60 days overdue, the largest first.

    These are the customers whose invoices are close to collections.
    """
    risky = [row for row in report.rows if row.days_61_90 + row.over_90 >= minimum_overdue]
    return tuple(sorted(risky, key=lambda row: (-(row.days_61_90 + row.over_90), row.customer_id)))


@dataclass(frozen=True)
class PaymentBehavior:
    """How one customer pays: invoices settled, how long it took on average, and how many were late.

    An invoice is late when it took longer to settle than its payment terms.
    """

    customer_id: str
    customer_name: str
    settled: int
    average_days: Decimal
    late: int

    @property
    def late_share(self) -> Decimal:
        """The late invoices as a fraction of the settled ones, to four decimals."""
        return (Decimal(self.late) / self.settled).quantize(Decimal("0.0001"))


def payment_behavior(ledger: Ledger) -> tuple[PaymentBehavior, ...]:
    """Return how each customer with a settled invoice pays, the slowest payer first.

    Customers are sorted by average days, longest first, and by customer ID on a tie.
    """
    rows = []
    for customer_id in ledger.customer_ids():
        invoices = ledger.invoices(customer_id)
        days = [(invoice, ledger.days_to_pay(invoice.number)) for invoice in invoices]
        settled = [(invoice, taken) for invoice, taken in days if taken is not None]
        if not settled:
            continue
        rows.append(
            PaymentBehavior(
                customer_id,
                invoices[0].customer.name,
                len(settled),
                ledger.average_days_to_pay(customer_id),
                sum(1 for invoice, taken in settled if taken > invoice.payment_terms_days),
            )
        )
    return tuple(sorted(rows, key=lambda row: (-row.average_days, row.customer_id)))


def average_open_age(ledger: Ledger, on: date) -> Decimal | None:
    """Return how many days the open invoices of a day have been open on average, weighted by amount, to one decimal.

    The age counts from the issue date. None when nothing is open.
    """
    items = [
        (ledger.open_amount(invoice.number, on), (on - invoice.issue_date).days)
        for invoice in ledger.invoices(on=on)
        if is_open(ledger.open_amount(invoice.number, on))
    ]
    return weighted_average_age(items)


def collection_effectiveness_index(ledger: Ledger, start: date, end: date) -> Decimal | None:
    """Return the collection effectiveness index of a period, in percent to one decimal.

    It tells how much of what could have been collected was collected: what
    was open at the start plus what was billed, less what is open at the end,
    over the same less what is open at the end but not yet due. None when
    nothing was collectible.

    Raises:
        ValueError: If end is before start.
    """
    period = ReportPeriod(start, end)
    opening = sum_amounts(
        ledger.open_amount(invoice.number, period.day_before)
        for invoice in ledger.invoices(on=period.day_before)
        if is_open(ledger.open_amount(invoice.number, period.day_before))
    )
    billed = sum_amounts(invoice.total for invoice in ledger.invoices_between(period))
    closing_report = aging_report(ledger, period.end)
    return collection_effectiveness(opening, billed, closing_report.totals.total, closing_report.totals.current)


@dataclass(frozen=True)
class LedgerFinding:
    """Something in the ledger that a person should look at.

    kind names the check: "number_gap", "overpaid", "unapplied_credit" or "old_dispute".
    reference is the invoice number or the customer ID the finding is about.
    """

    kind: str
    reference: str
    message: str


def invoice_number_gaps(ledger: Ledger, prefix: str = "INV-") -> tuple[str, ...]:
    """Return the invoice numbers of a prefix that are missing between the lowest and the highest used number.

    Tax authorities in many countries want invoice numbers without gaps.
    Numbers use the width of the highest number. Numbers of other prefixes are ignored.
    """
    counters = sorted(
        counter for counter in (counter_of(invoice.number, prefix) for invoice in ledger.invoices()) if counter is not None
    )
    if not counters:
        return ()
    width = max(len(invoice.number) - len(prefix) for invoice in ledger.invoices() if counter_of(invoice.number, prefix) is not None)
    used = set(counters)
    return tuple(format_number(prefix, counter, width) for counter in range(counters[0], counters[-1] + 1) if counter not in used)


def ledger_findings(
    ledger: Ledger, on: date, *, credit_limit: Decimal = Decimal("500.00"), dispute_days: int = 30, prefix: str = "INV-"
) -> tuple[LedgerFinding, ...]:
    """Check the ledger for things that look wrong on a day and return what it finds, in the order of the checks.

    The checks are gaps in the invoice numbers of a prefix, invoices that
    are open for less than zero (paid too much), customers with unapplied
    credit above credit_limit, and disputes that have lasted longer than
    dispute_days.
    """
    findings = [
        LedgerFinding("number_gap", number, f"invoice number {number} is missing") for number in invoice_number_gaps(ledger, prefix)
    ]
    for invoice in ledger.invoices(on=on):
        amount = ledger.open_amount(invoice.number, on)
        if amount < 0:
            findings.append(LedgerFinding("overpaid", invoice.number, f"invoice {invoice.number} is overpaid by {-amount}"))
    for customer_id in ledger.customer_ids():
        credit = ledger.unapplied_credit(customer_id)
        if credit > credit_limit:
            findings.append(LedgerFinding("unapplied_credit", customer_id, f"customer {customer_id} has {credit} of unapplied credit"))
    for event in ledger.events():
        if event.kind == "dispute" and ledger.is_disputed(event.reference) and (on - event.day).days > dispute_days:
            findings.append(LedgerFinding("old_dispute", event.reference, f"dispute of {event.reference} is open since {event.day}"))
    return tuple(findings)


@dataclass(frozen=True)
class Debtor:
    """A customer who owes money on a day: what is open, what of it is overdue and the oldest due date."""

    customer_id: str
    customer_name: str
    open_amount: Decimal
    overdue_amount: Decimal
    oldest_due: date


def top_debtors(ledger: Ledger, on: date, count: int = 10) -> tuple[Debtor, ...]:
    """Return the customers who owe the most on a day, the biggest debt first, at most count of them.

    Ties are sorted by customer ID. Only open invoices count.
    """
    owed: dict[str, list] = {}
    for invoice in ledger.invoices(on=on):
        amount = ledger.open_amount(invoice.number, on)
        if not is_open(amount):
            continue
        entry = owed.setdefault(invoice.customer.customer_id, [invoice.customer.name, ZERO, ZERO, invoice.due_date])
        entry[1] += amount
        if is_overdue(invoice.due_date, on, amount):
            entry[2] += amount
        entry[3] = min(entry[3], invoice.due_date)
    debtors = [Debtor(customer_id, name, total, overdue, oldest) for customer_id, (name, total, overdue, oldest) in owed.items()]
    return tuple(sorted(debtors, key=lambda debtor: (-debtor.open_amount, debtor.customer_id))[: max(count, 0)])


def customer_aging(ledger: Ledger, customer_id: str, on: date) -> AgingRow:
    """Return the aging row of one customer on a day. A customer with nothing open gets a row of zeros.

    The row has an empty name when the customer has no open invoice.
    """
    for row in aging_report(ledger, on).rows:
        if row.customer_id == customer_id:
            return row
    return AgingRow(customer_id, "")


def overdue_trend(ledger: Ledger, days: Iterable[date]) -> tuple[tuple[date, Decimal, Decimal], ...]:
    """Return the open total and the overdue total on each of several days, in the order given.

    Each entry is the day, what was open and the part of it past its due
    date, as the books stood on that day. Collections staff plot it to see
    whether overdue debt grows.
    """
    trend = []
    for day in days:
        report = aging_report(ledger, day)
        trend.append((day, report.totals.total, overdue_total(report)))
    return tuple(trend)
