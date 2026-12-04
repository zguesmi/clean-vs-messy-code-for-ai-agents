"""The aging report: what customers owe, grouped by how late it is."""

from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from enum import Enum

from invoicing.core.money import ZERO, sum_amounts
from invoicing.payments.balances import is_open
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
