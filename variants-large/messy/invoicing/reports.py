import csv
import dataclasses
import io
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import date, timedelta
from decimal import Decimal
from enum import Enum

from invoicing.utils import (
    ReportPeriod,
    ZERO,
    add_months,
    allocate_amount,
    average_amount,
    counter_of,
    format_amount,
    format_number,
    format_percent,
    is_open,
    median_amount,
    month_period,
    months_in,
    months_of_year,
    percent_rate,
    quarter_label,
    quarters_of_year,
    round_to_cents,
    sum_amounts,
)
from invoicing.models import (
    CreditCheck,
    CreditReview,
    Customer,
    CustomerTier,
    EU_COUNTRIES,
    PaymentError,
    SubscriptionError,
    TaxCategory,
    TaxTable,
    TaxTreatment,
    bar_chart,
    credit_check,
    credit_limit_for,
    entry_row,
    indent,
    join_sections,
    jurisdiction_name,
    key_value_rows,
    net_by_category,
    open_item_row,
    plural,
    quantities_by_sku,
    report_header,
    report_row,
    review_credit_limit,
    signed,
    summary_row,
    tax_treatment,
    text_table,
    tier_benefits,
    tier_for_spend,
    two_columns,
    wrap,
)
from invoicing.invoice import Invoice, payment_terms_days
from invoicing.orders import Order, OrderStatus
from invoicing.subscriptions import Subscription, SubscriptionOverview, SubscriptionStatus, unused_amount, used_amount
from invoicing.payments import (
    Allocation,
    Ledger,
    LedgerEvent,
    Payment,
    PaymentMethod,
    PlannedPayment,
    Reconciliation,
    Reminder,
    collection_effectiveness,
    credit_utilization,
    days_overdue,
    is_overdue,
    plan_status,
    reminders_due,
    send_reminders,
    weighted_average_age,
)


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


@dataclass(frozen=True)
class PlanRecurringRevenue:
    """Recurring revenue of the active subscriptions on one plan."""

    plan_code: str
    subscriptions: int
    monthly: Decimal


@dataclass(frozen=True)
class SubscriptionSummary:
    """The subscriptions of a business on one day.

    monthly_recurring_revenue is what active subscriptions bill per month,
    before tax, with a yearly plan counted as a twelfth. plans lists the
    plans with active subscriptions, sorted by plan code.
    """

    on: date
    active: int
    paused: int
    cancelled: int
    monthly_recurring_revenue: Decimal
    plans: tuple[PlanRecurringRevenue, ...]

    @property
    def annual_recurring_revenue(self) -> Decimal:
        """Twelve months of monthly recurring revenue."""
        return self.monthly_recurring_revenue * 12


def deferred_revenue(subscriptions: Iterable[Subscription], on: date) -> Decimal:
    """Return the revenue of the unused days of the current billing periods on a day.

    Periods are billed in advance, so the price of the current period of an
    active subscription is deferred until its days are used. Paused and
    cancelled subscriptions and subscriptions that start after the day defer
    nothing. The amount is before tax.
    """
    return sum_amounts(_deferred_amount(subscription, on) for subscription in subscriptions)


def earned_revenue(subscriptions: Iterable[Subscription], on: date) -> Decimal:
    """Return the revenue of the used days of the current billing periods on a day.

    It is the other part of the period price: earned plus deferred is the
    price of the periods that are billed in advance.
    """
    return sum_amounts(_earned_amount(subscription, on) for subscription in subscriptions)


def monthly_recurring_revenue(subscriptions: Iterable[Subscription], on: date) -> Decimal:
    """Return what active subscriptions bill per month on a day, before tax.

    A subscription counts from its start date. A yearly period price counts
    as a twelfth. Seats and add-ons are part of the price.
    """
    return sum_amounts(_monthly_amount(subscription) for subscription in subscriptions if _is_recurring(subscription, on))


def subscription_summary(subscriptions: Iterable[Subscription], on: date) -> SubscriptionSummary:
    """Return the status counts and the recurring revenue of subscriptions on a day.

    Subscriptions that start after the day are not counted.
    """
    started = [subscription for subscription in subscriptions if subscription.start_date <= on]
    recurring = [subscription for subscription in started if _is_recurring(subscription, on)]
    plans = []
    for code in sorted({subscription.plan.code for subscription in recurring}):
        on_plan = [subscription for subscription in recurring if subscription.plan.code == code]
        plans.append(PlanRecurringRevenue(code, len(on_plan), sum_amounts(_monthly_amount(s) for s in on_plan)))
    return SubscriptionSummary(
        on,
        len(recurring),
        sum(1 for s in started if s.status is SubscriptionStatus.PAUSED),
        sum(1 for s in started if s.status is SubscriptionStatus.CANCELLED),
        sum_amounts(plan.monthly for plan in plans),
        tuple(plans),
    )


@dataclass(frozen=True)
class ForecastMonth:
    """The billing expected in one calendar month."""

    label: str
    renewals: int
    expected: Decimal


@dataclass(frozen=True)
class MrrMovement:
    """How the monthly recurring revenue moved in a period: what new subscriptions added and cancelled ones took away."""

    new: Decimal
    lost: Decimal

    @property
    def net(self) -> Decimal:
        return self.new - self.lost


def renewal_forecast(subscriptions: Iterable[Subscription], start: date, end: date) -> tuple[ForecastMonth, ...]:
    """Forecast what active subscriptions will bill from start to end, month by month.

    A renewal counts on the day its billing period starts and with the total
    a preview gives, including tax. Subscriptions that cannot be billed on
    such a day, for example after the end of a fixed term, are left out for
    it. Months without renewals are shown with zero.

    Raises:
        ValueError: If end is before start.
    """
    period = ReportPeriod(start, end)
    subscriptions = [subscription for subscription in subscriptions if subscription.status is SubscriptionStatus.ACTIVE]
    months: dict[str, list[Decimal]] = {}
    for month in months_in(period):
        months[f"{month.start:%Y-%m}"] = []
    for subscription in subscriptions:
        for day in subscription.renewal_dates(period.start, period.end):
            try:
                months[f"{day:%Y-%m}"].append(subscription.preview_renewal(day).total)
            except SubscriptionError:
                continue
    return tuple(ForecastMonth(label, len(totals), sum_amounts(totals)) for label, totals in months.items())


def mrr_movement(subscriptions: Iterable[Subscription], start: date, end: date) -> MrrMovement:
    """Return the recurring revenue that began and ended in a period, per month, before tax.

    A subscription is new when it started in the period and lost when it was
    cancelled in the period. One that did both counts for both.
    """
    period = ReportPeriod(start, end)
    subscriptions = list(subscriptions)
    new = sum_amounts(_monthly_amount(s) for s in subscriptions if period.contains(s.start_date))
    lost = sum_amounts(_monthly_amount(s) for s in subscriptions if s.ended_on is not None and period.contains(s.ended_on))
    return MrrMovement(new, lost)


def churn_rate(subscriptions: Iterable[Subscription], start: date, end: date) -> Decimal | None:
    """Return the share of subscriptions that were cancelled in a period, as a fraction rounded to four decimals.

    The share is of the subscriptions that were running when the period
    started: begun before the first day and not ended before it. Returns None
    when none were running, because the share has no meaning then.
    """
    period = ReportPeriod(start, end)
    running = [
        subscription
        for subscription in subscriptions
        if subscription.start_date < period.start and (subscription.ended_on is None or subscription.ended_on >= period.start)
    ]
    if not running:
        return None
    lost = sum(1 for subscription in running if subscription.ended_on is not None and period.contains(subscription.ended_on))
    return (Decimal(lost) / len(running)).quantize(Decimal("0.0001"))


def _is_recurring(subscription: Subscription, on: date) -> bool:
    return subscription.status is SubscriptionStatus.ACTIVE and subscription.start_date <= on


def _monthly_amount(subscription: Subscription) -> Decimal:
    return round_to_cents(subscription.period_price * subscription.periods_per_year / 12)


def _deferred_amount(subscription: Subscription, on: date) -> Decimal:
    if subscription.status is not SubscriptionStatus.ACTIVE or on < subscription.start_date:
        return ZERO
    start, end = subscription.current_period(on)
    return unused_amount(subscription.billed_price_with(subscription.plan, on), start, end, on)


def _earned_amount(subscription: Subscription, on: date) -> Decimal:
    if subscription.status is not SubscriptionStatus.ACTIVE or on < subscription.start_date:
        return ZERO
    start, end = subscription.current_period(on)
    return used_amount(subscription.billed_price_with(subscription.plan, on), start, end, on)


def recognition_schedule(subscription: Subscription, on: date) -> tuple[tuple[str, Decimal], ...]:
    """Return how the price of the billing period of a day is recognized as revenue, month by month.

    A period billed in advance earns its price in equal monthly parts: a
    yearly price is twelve parts, a monthly price is one. The parts are in
    whole cents and add up to the price. Each part has the label of its
    month, such as "2026-03", counted from the start of the period. The price
    is before tax. Paused and cancelled subscriptions have no schedule.

    Raises:
        SubscriptionError: If the day is before the subscription starts.
    """
    if not subscription.is_active:
        return ()
    start, _ = subscription.current_period(on)
    months = subscription.plan.period.months
    parts = allocate_amount(subscription.billed_price_with(subscription.plan, on), [1] * months)
    return tuple((f"{add_months(start, index):%Y-%m}", amount) for index, amount in enumerate(parts))


@dataclass(frozen=True)
class RevenueRow:
    """Revenue of one tax category."""

    category: TaxCategory
    invoiced: Decimal
    credited: Decimal

    @property
    def net(self) -> Decimal:
        return self.invoiced - self.credited


@dataclass(frozen=True)
class RevenueReport:
    """Revenue of one period, in total and by tax category in TaxCategory order.

    Revenue is the net of a document: the subtotal after discounts, without tax.
    """

    start: date
    end: date
    rows: tuple[RevenueRow, ...]

    @property
    def invoiced(self) -> Decimal:
        return sum_amounts(row.invoiced for row in self.rows)

    @property
    def credited(self) -> Decimal:
        return sum_amounts(row.credited for row in self.rows)

    @property
    def net(self) -> Decimal:
        return self.invoiced - self.credited


@dataclass(frozen=True)
class PeriodRevenue:
    """Revenue of one month or quarter. label is the period as text, such as "2026-03" or "2026-Q1"."""

    label: str
    start: date
    end: date
    invoiced: Decimal
    credited: Decimal

    @property
    def net(self) -> Decimal:
        return self.invoiced - self.credited


@dataclass(frozen=True)
class CustomerRevenue:
    """Revenue of one customer in a period."""

    customer_id: str
    customer_name: str
    invoiced: Decimal
    credited: Decimal

    @property
    def net(self) -> Decimal:
        return self.invoiced - self.credited


@dataclass(frozen=True)
class SkuRevenue:
    """Goods sold under one SKU in a period.

    quantity and line_total count credit notes as minus. line_total is the
    price of the lines before discounts and tax.
    """

    sku: str
    description: str
    quantity: int
    line_total: Decimal


@dataclass(frozen=True)
class TierRecommendation:
    """The tier a customer has earned with the spend of the last twelve months."""

    customer_id: str
    customer_name: str
    current_tier: CustomerTier
    spend: Decimal
    recommended_tier: CustomerTier

    @property
    def change(self) -> str:
        """"upgrade", "downgrade" or "keep"."""
        order = list(CustomerTier)
        difference = order.index(self.recommended_tier) - order.index(self.current_tier)
        return "upgrade" if difference > 0 else "downgrade" if difference < 0 else "keep"


@dataclass(frozen=True)
class CashRow:
    """Money received by one payment method in a period."""

    method: PaymentMethod
    payments: int
    amount: Decimal
    fees: Decimal

    @property
    def net(self) -> Decimal:
        return self.amount - self.fees


@dataclass(frozen=True)
class CashReport:
    """Payments received in a period, by payment method in PaymentMethod order. Methods without payments are left out."""

    start: date
    end: date
    rows: tuple[CashRow, ...]

    @property
    def amount(self) -> Decimal:
        return sum_amounts(row.amount for row in self.rows)

    @property
    def fees(self) -> Decimal:
        return sum_amounts(row.fees for row in self.rows)

    @property
    def net(self) -> Decimal:
        return self.amount - self.fees


@dataclass(frozen=True)
class BacklogRow:
    """Orders in one status and what is left to ship of them."""

    status: OrderStatus
    orders: int
    unshipped_units: int
    unshipped_value: Decimal


@dataclass(frozen=True)
class InvoiceStatistics:
    """How big the invoices of a period were, by net revenue. All amounts are zero for a period without invoices."""

    count: int
    total: Decimal
    average: Decimal
    median: Decimal
    largest: Decimal
    smallest: Decimal


def net_revenue(invoice: Invoice) -> Decimal:
    """Return the revenue of one invoice: its net, without tax."""
    return invoice.totals.net


def revenue_report(ledger: Ledger, start: date, end: date) -> RevenueReport:
    """Return the revenue of the documents issued from start to end, both days included.

    Raises:
        ValueError: If end is before start.
    """
    period = ReportPeriod(start, end)
    invoiced: dict[TaxCategory, Decimal] = {}
    credited: dict[TaxCategory, Decimal] = {}
    for invoice in ledger.invoices_between(period):
        _add(invoiced, net_by_category(invoice.line_items, invoice.totals))
    for note in ledger.credit_notes_between(period):
        _add(credited, net_by_category(note.line_items, note.totals))
    rows = tuple(
        RevenueRow(category, invoiced.get(category, ZERO), credited.get(category, ZERO))
        for category in TaxCategory
        if category in invoiced or category in credited
    )
    return RevenueReport(period.start, period.end, rows)


def revenue_by_month(ledger: Ledger, year: int) -> tuple[PeriodRevenue, ...]:
    """Return the revenue of each of the twelve months of a year."""
    return tuple(_period_revenue(ledger, period, f"{period.start:%Y-%m}") for period in months_of_year(year))


def revenue_by_quarter(ledger: Ledger, year: int) -> tuple[PeriodRevenue, ...]:
    """Return the revenue of each of the four quarters of a year."""
    return tuple(
        _period_revenue(ledger, period, quarter_label(period.start)) for period in quarters_of_year(year)
    )


def growth_percent(current: Decimal, previous: Decimal) -> Decimal | None:
    """Return how much current is above previous, in percent, rounded to two decimals.

    The result is negative when current is lower. None when previous is not above zero.
    """
    if previous <= 0:
        return None
    return percent_rate(current - previous, previous) if current >= previous else -percent_rate(previous - current, previous)


def revenue_by_customer(ledger: Ledger, start: date, end: date) -> tuple[CustomerRevenue, ...]:
    """Return the revenue of each customer, the customer with the highest net revenue first.

    Customers with equal net revenue are sorted by customer ID. Customers
    without a document in the period are left out.
    """
    period = ReportPeriod(start, end)
    invoiced: dict[str, Decimal] = {}
    credited: dict[str, Decimal] = {}
    names: dict[str, str] = {}
    for invoice in ledger.invoices_between(period):
        customer = invoice.customer
        names[customer.customer_id] = customer.name
        invoiced[customer.customer_id] = invoiced.get(customer.customer_id, ZERO) + invoice.totals.net
    for note in ledger.credit_notes_between(period):
        customer = note.customer
        names[customer.customer_id] = customer.name
        credited[customer.customer_id] = credited.get(customer.customer_id, ZERO) + note.totals.net
    rows = [CustomerRevenue(cid, names[cid], invoiced.get(cid, ZERO), credited.get(cid, ZERO)) for cid in names]
    return tuple(sorted(rows, key=lambda row: (-row.net, row.customer_id)))


def top_customers(ledger: Ledger, start: date, end: date, count: int = 5) -> tuple[CustomerRevenue, ...]:
    """Return the customers with the highest net revenue in a period, at most count of them."""
    return revenue_by_customer(ledger, start, end)[: max(count, 0)]


def revenue_by_sku(ledger: Ledger, start: date, end: date) -> tuple[SkuRevenue, ...]:
    """Return what each SKU sold in a period, the SKU with the highest line total first.

    Lines without a SKU are left out. Credit notes take units and value away.
    """
    period = ReportPeriod(start, end)
    sold: dict[str, list] = {}
    for sign, lines in _lines_with_sign(ledger, period):
        for line in lines:
            if not line.sku:
                continue
            entry = sold.setdefault(line.sku, [line.description, 0, ZERO])
            entry[1] += sign * line.quantity
            entry[2] += sign * line.total
    rows = [SkuRevenue(sku, description, quantity, total) for sku, (description, quantity, total) in sold.items()]
    return tuple(sorted(rows, key=lambda row: (-row.line_total, row.sku)))


def trailing_revenue(ledger: Ledger, customer_id: str, on: date, months: int = 12) -> Decimal:
    """Return the net revenue of a customer over the last months months, up to and including a day.

    The span starts the day after the same day of the month, months months
    back, so twelve months from 2026-12-31 start on 2026-01-01.
    """
    start = add_months(on, -months) + timedelta(days=1)
    rows = revenue_by_customer(ledger, start, on)
    return next((row.net for row in rows if row.customer_id == customer_id), ZERO)


def tier_recommendations(ledger: Ledger, on: date) -> tuple[TierRecommendation, ...]:
    """Return the tier each customer has earned with the spend of the last twelve months up to a day.

    Customers are sorted by customer ID. The spend is the net revenue.
    """
    recommendations = []
    for customer_id in ledger.customer_ids():
        customer = ledger.invoices(customer_id)[0].customer
        spend = trailing_revenue(ledger, customer_id, on)
        recommendations.append(TierRecommendation(customer_id, customer.name, customer.tier, spend, tier_for_spend(spend)))
    return tuple(recommendations)


def cash_report(ledger: Ledger, start: date, end: date) -> CashReport:
    """Return the payments received from start to end, both days included, by payment method."""
    period = ReportPeriod(start, end)
    rows = []
    payments = ledger.payments_between(period)
    for method in PaymentMethod:
        selected = [payment for payment in payments if payment.method is method]
        if selected:
            rows.append(
                CashRow(
                    method,
                    len(selected),
                    sum_amounts(payment.amount for payment in selected),
                    sum_amounts(payment.processing_fee for payment in selected),
                )
            )
    return CashReport(period.start, period.end, tuple(rows))


def order_backlog(orders: Iterable[Order]) -> tuple[BacklogRow, ...]:
    """Return what is left to ship, grouped by order status in OrderStatus order.

    Statuses without orders are left out. The value of unshipped units is
    their line price, before discounts and tax. Cancelled orders and draft
    orders have shipped nothing, so all their units count as unshipped.
    """
    rows = []
    orders = list(orders)
    for status in OrderStatus:
        selected = [order for order in orders if order.status is status]
        if not selected:
            continue
        units = 0
        value = ZERO
        for order in selected:
            waiting = order.backorder if order.backorder or order.status.accepts_shipments else quantities_by_sku(order.line_items)
            units += sum(waiting.values())
            value += sum_amounts(_unshipped_value(order, waiting))
        rows.append(BacklogRow(status, len(selected), units, value))
    return tuple(rows)


def _unshipped_value(order: Order, waiting: dict[str, int]) -> list[Decimal]:
    remaining = dict(waiting)
    values = []
    for line in order.line_items:
        quantity = min(line.quantity, remaining.get(line.sku, 0))
        if quantity:
            remaining[line.sku] -= quantity
            values.append(line.with_quantity(quantity).total)
    return values


def _period_revenue(ledger: Ledger, period: ReportPeriod, label: str) -> PeriodRevenue:
    report = revenue_report(ledger, period.start, period.end)
    return PeriodRevenue(label, period.start, period.end, report.invoiced, report.credited)


def _lines_with_sign(ledger: Ledger, period: ReportPeriod):
    for invoice in ledger.invoices_between(period):
        yield 1, invoice.line_items
    for note in ledger.credit_notes_between(period):
        yield -1, note.line_items


def _add(target: dict[TaxCategory, Decimal], amounts: dict[TaxCategory, Decimal]) -> None:
    for category, amount in amounts.items():
        target[category] = target.get(category, ZERO) + amount


def invoice_statistics(ledger: Ledger, start: date, end: date) -> InvoiceStatistics:
    """Return the number of invoices of a period and the total, average, median, largest and smallest net revenue.

    Raises:
        ValueError: If end is before start.
    """
    nets = [net_revenue(invoice) for invoice in ledger.invoices_between(ReportPeriod(start, end))]
    if not nets:
        return InvoiceStatistics(0, ZERO, ZERO, ZERO, ZERO, ZERO)
    return InvoiceStatistics(len(nets), sum_amounts(nets), average_amount(nets), median_amount(nets), max(nets), min(nets))


def customer_concentration(ledger: Ledger, start: date, end: date, top: int = 3) -> Decimal | None:
    """Return the share of the net revenue that the top customers bring, as a fraction rounded to four decimals.

    A business that earns most of its revenue from a few customers is at
    risk when one of them leaves. Returns None when the period has no revenue.
    """
    rows = revenue_by_customer(ledger, start, end)
    total = sum_amounts(row.net for row in rows)
    if total <= 0:
        return None
    return (sum_amounts(row.net for row in rows[: max(top, 0)]) / total).quantize(Decimal("0.0001"))


@dataclass(frozen=True)
class Dashboard:
    """The key figures of a business on one day, for the month that day is in.

    Revenue is the net of the documents issued from the first day of the
    month up to the day. open_total is everything customers owe and
    overdue_share the part of it past its due date. mrr and backlog_units
    are zero when no subscriptions or orders are given.
    """

    on: date
    revenue_to_date: Decimal
    credited_to_date: Decimal
    cash_received_to_date: Decimal
    open_total: Decimal
    overdue_share: Decimal | None
    reminders_due: int
    monthly_recurring_revenue: Decimal
    backlog_units: int

    @property
    def net_revenue_to_date(self) -> Decimal:
        return self.revenue_to_date - self.credited_to_date


def dashboard(ledger: Ledger, on: date, subscriptions: Iterable = (), orders: Iterable[Order] = ()) -> Dashboard:
    """Collect the key figures of a business on a day into one record.

    The revenue and cash figures cover the month of the day up to the day.
    Subscriptions and orders are optional.
    """
    month_start = on.replace(day=1)
    revenue = revenue_report(ledger, month_start, on)
    cash = cash_report(ledger, month_start, on)
    aging = aging_report(ledger, on)
    return Dashboard(
        on,
        revenue.invoiced,
        revenue.credited,
        cash.amount,
        aging.totals.total,
        overdue_share(aging),
        len(reminders_due(ledger, on)),
        monthly_recurring_revenue(subscriptions, on),
        sum(row.unshipped_units for row in order_backlog(orders)),
    )


@dataclass(frozen=True)
class GroupRevenue:
    """Revenue of a group of customers: a country or a tier. key is the country code or the tier name."""

    key: str
    customers: int
    invoiced: Decimal
    credited: Decimal

    @property
    def net(self) -> Decimal:
        return self.invoiced - self.credited


def revenue_by_country(ledger: Ledger, start: date, end: date) -> tuple[GroupRevenue, ...]:
    """Return the revenue of the customers of each country in a period, the highest net first.

    A customer counts in the country of its address. Ties are sorted by country code.
    """
    return _revenue_by_group(ledger, start, end, lambda customer: customer.address.country)


def revenue_by_tier(ledger: Ledger, start: date, end: date) -> tuple[GroupRevenue, ...]:
    """Return the revenue of the customers of each tier in a period, the highest net first.

    A customer counts in the tier it has on the documents. Ties are sorted by tier name.
    """
    return _revenue_by_group(ledger, start, end, lambda customer: customer.tier.value)


def _revenue_by_group(ledger: Ledger, start: date, end: date, key) -> tuple[GroupRevenue, ...]:
    groups: dict[str, list] = {}
    for row, customer in _customer_rows(ledger, start, end):
        entry = groups.setdefault(key(customer), [set(), ZERO, ZERO])
        entry[0].add(row.customer_id)
        entry[1] += row.invoiced
        entry[2] += row.credited
    rows = [GroupRevenue(name, len(ids), invoiced, credited) for name, (ids, invoiced, credited) in groups.items()]
    return tuple(sorted(rows, key=lambda row: (-row.net, row.key)))


def _customer_rows(ledger: Ledger, start: date, end: date):
    customers = {}
    period = ReportPeriod(start, end)
    for invoice in ledger.invoices_between(period):
        customers[invoice.customer.customer_id] = invoice.customer
    for note in ledger.credit_notes_between(period):
        customers[note.customer.customer_id] = note.customer
    return [(row, customers[row.customer_id]) for row in revenue_by_customer(ledger, start, end)]


@dataclass(frozen=True)
class TaxReportRow:
    """Tax of one jurisdiction and tax category. Credit notes are taken off."""

    jurisdiction: str
    category: TaxCategory
    rate: Decimal
    taxable_amount: Decimal
    tax: Decimal


@dataclass(frozen=True)
class TaxReport:
    """Tax of one period.

    zero_rated_net is the net of zero-rated goods sold to taxed customers.
    exempt_net is the net sold to tax exempt customers. Both have no tax row.
    """

    start: date
    end: date
    rows: tuple[TaxReportRow, ...]
    zero_rated_net: Decimal
    exempt_net: Decimal

    @property
    def total_taxable(self) -> Decimal:
        return sum_amounts(row.taxable_amount for row in self.rows)

    @property
    def total_tax(self) -> Decimal:
        return sum_amounts(row.tax for row in self.rows)


def tax_report(ledger: Ledger, start: date, end: date) -> TaxReport:
    """Return the tax of the documents issued from start to end, both days included.

    Invoices add to a row and credit notes take from it.

    Raises:
        ValueError: If end is before start.
    """
    period = ReportPeriod(start, end)
    collector = _Collector()
    for invoice in ledger.invoices_between(period):
        collector.add(invoice.customer, invoice.tax_table, invoice.line_items, invoice.totals, 1)
    for note in ledger.credit_notes_between(period):
        collector.add(note.customer, note.tax_table, note.line_items, note.totals, -1)
    return collector.report(period)


class _Collector:
    """Sums tax lines over documents. Sign is 1 for an invoice and -1 for a credit note."""

    def __init__(self) -> None:
        self._cells: dict[tuple[str, TaxCategory, Decimal], list[Decimal]] = {}
        self._zero_rated = ZERO
        self._exempt = ZERO

    def add(self, customer: Customer | None, tax_table: TaxTable, line_items, totals, sign: int) -> None:
        if customer is None or customer.tax_exempt:
            self._exempt += sign * totals.net
            return
        jurisdiction = tax_table.jurisdiction_for(customer.address)
        for line in totals.tax_lines:
            cell = self._cells.setdefault((jurisdiction, line.category, line.rate), [ZERO, ZERO])
            cell[0] += sign * line.taxable_amount
            cell[1] += sign * line.tax
        self._zero_rated += sign * net_by_category(line_items, totals).get(TaxCategory.ZERO, ZERO)

    def report(self, period: ReportPeriod) -> TaxReport:
        order = list(TaxCategory)
        keys = sorted(self._cells, key=lambda key: (key[0], order.index(key[1]), key[2]))
        rows = tuple(TaxReportRow(*key, *self._cells[key]) for key in keys)
        return TaxReport(period.start, period.end, rows, self._zero_rated, self._exempt)


@dataclass(frozen=True)
class ReverseChargeRow:
    """Sales to one customer that were reverse charged: the buyer pays the tax in their own country."""

    customer_id: str
    vat_id: str
    net: Decimal


def reverse_charge_report(ledger: Ledger, start: date, end: date) -> tuple[ReverseChargeRow, ...]:
    """Return the net sales that were reverse charged from start to end, per customer sorted by customer ID.

    Credit notes take sales off. Customers whose sales net to zero are left out.
    This is the list that has to be reported to tax authorities.

    Raises:
        ValueError: If end is before start.
    """
    period = ReportPeriod(start, end)
    sales: dict[str, list] = {}
    for sign, document in _documents(ledger, period):
        customer = document.customer
        if customer is None or tax_treatment(customer, document.tax_table) is not TaxTreatment.REVERSE_CHARGE:
            continue
        entry = sales.setdefault(customer.customer_id, [customer.vat_id, ZERO])
        entry[1] += sign * document.totals.net
    return tuple(ReverseChargeRow(cid, vat_id, net) for cid, (vat_id, net) in sorted(sales.items()) if net)


def tax_report_by_quarter(ledger: Ledger, year: int) -> tuple[TaxReport, ...]:
    """Return the tax report of each of the four quarters of a year."""
    return tuple(tax_report(ledger, period.start, period.end) for period in quarters_of_year(year))


def tax_payable(report: TaxReport) -> Decimal:
    """Return the tax the business owes for a period: the tax charged, less the tax credited.

    It is the total of the rows. It is negative when credit notes took back
    more tax than invoices charged.
    """
    return report.total_tax


def _documents(ledger: Ledger, period: ReportPeriod):
    for invoice in ledger.invoices_between(period):
        yield 1, invoice
    for note in ledger.credit_notes_between(period):
        yield -1, note


@dataclass(frozen=True)
class VatReturn:
    """The figures of a periodic tax return for one jurisdiction.

    The net amounts are sales to customers of the jurisdiction, by tax
    category. output_tax is the tax charged less the tax credited.
    reverse_charge_net and exempt_net are sales outside the jurisdiction's
    tax, as in TaxReport.
    """

    jurisdiction: str
    start: date
    end: date
    standard_net: Decimal
    reduced_net: Decimal
    output_tax: Decimal
    zero_rated_net: Decimal
    exempt_net: Decimal
    reverse_charge_net: Decimal

    @property
    def taxable_net(self) -> Decimal:
        return self.standard_net + self.reduced_net


def vat_return(ledger: Ledger, start: date, end: date, jurisdiction: str = "DE") -> VatReturn:
    """Return the figures a business files for one jurisdiction and period.

    Raises:
        ValueError: If end is before start.
    """
    report = tax_report(ledger, start, end)
    key = jurisdiction.strip().upper()
    rows = [row for row in report.rows if row.jurisdiction == key]
    by_category = {category: sum_amounts(row.taxable_amount for row in rows if row.category is category) for category in TaxCategory}
    reverse = sum_amounts(row.net for row in reverse_charge_report(ledger, start, end))
    return VatReturn(
        key,
        report.start,
        report.end,
        by_category[TaxCategory.STANDARD],
        by_category[TaxCategory.REDUCED],
        sum_amounts(row.tax for row in rows),
        report.zero_rated_net,
        report.exempt_net,
        reverse,
    )


@dataclass(frozen=True)
class ConsumerSalesRow:
    """Sales to private customers in one EU country other than the seller's, and the tax charged on them."""

    country: str
    net: Decimal
    tax: Decimal


def eu_consumer_sales(ledger: Ledger, start: date, end: date) -> tuple[ConsumerSalesRow, ...]:
    """Return the net sales and the tax on them for each EU country of private customers, sorted by country.

    A private customer has no VAT ID. Sales inside the seller's country are
    left out, and so are sales to tax exempt customers. Credit notes take
    sales off. Countries whose sales and tax net to zero are left out.

    Raises:
        ValueError: If end is before start.
    """
    period = ReportPeriod(start, end)
    sales: dict[str, list[Decimal]] = {}
    for sign, document in _documents(ledger, period):
        customer = document.customer
        if customer is None or customer.tax_exempt or customer.vat_id:
            continue
        country = customer.address.country
        if country not in EU_COUNTRIES or country == document.tax_table.home_country:
            continue
        entry = sales.setdefault(country, [ZERO, ZERO])
        entry[0] += sign * document.totals.net
        entry[1] += sign * document.totals.tax
    return tuple(ConsumerSalesRow(country, net, tax) for country, (net, tax) in sorted(sales.items()) if net or tax)


@dataclass(frozen=True)
class CustomerTax:
    """What one customer paid in net sales and tax in a period, credit notes taken off."""

    customer_id: str
    customer_name: str
    net: Decimal
    tax: Decimal

    @property
    def total(self) -> Decimal:
        return self.net + self.tax


def tax_by_customer(ledger: Ledger, start: date, end: date) -> tuple[CustomerTax, ...]:
    """Return the net sales and the tax of each customer from start to end, sorted by customer ID.

    Customers whose sales and tax net to zero are left out. A customer
    asks for it when a tax statement is needed for its books.

    Raises:
        ValueError: If end is before start.
    """
    period = ReportPeriod(start, end)
    rows: dict[str, list] = {}
    for sign, document in _documents(ledger, period):
        customer = document.customer
        if customer is None:
            continue
        entry = rows.setdefault(customer.customer_id, [customer.name, ZERO, ZERO])
        entry[1] += sign * document.totals.net
        entry[2] += sign * document.totals.tax
    return tuple(CustomerTax(cid, name, net, tax) for cid, (name, net, tax) in sorted(rows.items()) if net or tax)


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


TOTAL = "TOTAL"


def report_to_csv(report: object) -> str:
    """Return a report as CSV text with a header row and one line per row.

    Aging, revenue, cash and tax reports end with a TOTAL row. A statement
    starts with its opening balance and ends with its closing balance. Lines
    end with a line feed. Amounts have two decimals.

    Reports that are tuples of rows, such as revenue_by_month, take the
    header of their row type. An empty tuple gives an empty text, because it
    does not say which rows it would hold.

    Raises:
        TypeError: If report is not a report of this library.
    """
    if isinstance(report, tuple):
        rows = _tuple_rows(report)
    elif type(report) in _RECORDS:
        rows = _record_rows(report)
    elif type(report) in _WRITERS:
        rows = _WRITERS[type(report)](report)
    else:
        raise TypeError(f"cannot export {type(report).__name__} as CSV")
    buffer = io.StringIO()
    csv.writer(buffer, lineterminator="\n").writerows(rows)
    return buffer.getvalue()


def _aging_rows(report: AgingReport) -> list[list]:
    header = ["customer_id", "customer_name", "current", "days_1_30", "days_31_60", "days_61_90", "over_90", "total"]
    rows = [header]
    for row in report.rows:
        rows.append(_aging_cells(row.customer_id, row.customer_name, row))
    rows.append(_aging_cells(TOTAL, "", report.totals))
    return rows


def _aging_cells(customer_id, name, row) -> list:
    return [customer_id, name, row.current, row.days_1_30, row.days_31_60, row.days_61_90, row.over_90, row.total]


def _revenue_rows(report: RevenueReport) -> list[list]:
    rows = [["category", "invoiced", "credited", "net"]]
    rows += [[row.category.value, row.invoiced, row.credited, row.net] for row in report.rows]
    rows.append([TOTAL, report.invoiced, report.credited, report.net])
    return rows


def _tax_rows(report: TaxReport) -> list[list]:
    rows = [["jurisdiction", "category", "rate", "taxable_amount", "tax"]]
    rows += [[row.jurisdiction, row.category.value, row.rate, row.taxable_amount, row.tax] for row in report.rows]
    rows.append([TOTAL, "", "", report.total_taxable, report.total_tax])
    return rows


def _statement_rows(report: Statement) -> list[list]:
    rows = [["date", "kind", "reference", "amount", "balance"]]
    rows.append(["", "opening balance", "", "", report.opening_balance])
    rows += [[entry.day.isoformat(), entry.kind, entry.reference, entry.amount, entry.balance] for entry in report.entries]
    rows.append(["", "closing balance", "", "", report.closing_balance])
    return rows


def _cash_rows(report: CashReport) -> list[list]:
    rows = [["method", "payments", "amount", "fees", "net"]]
    rows += [[row.method.value, row.payments, row.amount, row.fees, row.net] for row in report.rows]
    rows.append([TOTAL, sum(row.payments for row in report.rows), report.amount, report.fees, report.net])
    return rows


def _summary_rows(report: SubscriptionSummary) -> list[list]:
    rows = [["plan", "subscriptions", "monthly"]]
    rows += [[plan.plan_code, plan.subscriptions, plan.monthly] for plan in report.plans]
    rows.append([TOTAL, report.active, report.monthly_recurring_revenue])
    return rows


# Reports that are one record. They export as a header of field names and one row.
_RECORDS = {Dashboard, AccountSummary, InvoiceStatistics, VatReturn}


_WRITERS = {
    AgingReport: _aging_rows,
    RevenueReport: _revenue_rows,
    TaxReport: _tax_rows,
    Statement: _statement_rows,
    CashReport: _cash_rows,
    SubscriptionSummary: _summary_rows,
}


# Header and cells of the reports that are tuples of rows, by row type.
_ROW_TABLES = {
    PeriodRevenue: (["period", "start", "end", "invoiced", "credited", "net"], lambda r: [r.label, r.start, r.end, r.invoiced, r.credited, r.net]),
    CustomerRevenue: (["customer_id", "customer_name", "invoiced", "credited", "net"], lambda r: [r.customer_id, r.customer_name, r.invoiced, r.credited, r.net]),
    SkuRevenue: (["sku", "description", "quantity", "line_total"], lambda r: [r.sku, r.description, r.quantity, r.line_total]),
    TierRecommendation: (
        ["customer_id", "customer_name", "current_tier", "spend", "recommended_tier", "change"],
        lambda r: [r.customer_id, r.customer_name, r.current_tier.value, r.spend, r.recommended_tier.value, r.change],
    ),
    AgingDetail: (
        ["invoice_number", "customer_id", "due_date", "days_overdue", "open_amount", "bucket"],
        lambda r: [r.invoice_number, r.customer_id, r.due_date, r.days_overdue, r.open_amount, r.bucket.value],
    ),
    GroupRevenue: (["key", "customers", "invoiced", "credited", "net"], lambda r: [r.key, r.customers, r.invoiced, r.credited, r.net]),
    Debtor: (
        ["customer_id", "customer_name", "open_amount", "overdue_amount", "oldest_due"],
        lambda r: [r.customer_id, r.customer_name, r.open_amount, r.overdue_amount, r.oldest_due],
    ),
    ConsumerSalesRow: (["country", "net", "tax"], lambda r: [r.country, r.net, r.tax]),
    ReverseChargeRow: (["customer_id", "vat_id", "net"], lambda r: [r.customer_id, r.vat_id, r.net]),
    BacklogRow: (
        ["status", "orders", "unshipped_units", "unshipped_value"],
        lambda r: [r.status.value, r.orders, r.unshipped_units, r.unshipped_value],
    ),
}


def _record_rows(record: object) -> list[list]:
    """Return a record of one row, such as a dashboard, as a header of its field names and one row of values."""
    names = [field.name for field in dataclasses.fields(record)]
    return [names, [getattr(record, name) for name in names]]


def _tuple_rows(report: tuple) -> list[list]:
    if not report:
        return []
    row_type = type(report[0])
    if row_type not in _ROW_TABLES:
        raise TypeError(f"cannot export rows of {row_type.__name__} as CSV")
    header, cells = _ROW_TABLES[row_type]
    return [header, *(cells(row) for row in report)]


def render_statement(statement: Statement) -> str:
    """Return the statement as fixed-width text.

    The text has a header, the opening balance, one row per entry, the closing
    balance and, when invoices are still open, one row per open invoice.
    """
    return join_sections(
        [
            [f"Statement {statement.customer_id}", f"Period: {statement.start.isoformat()} to {statement.end.isoformat()}"],
            _account(statement),
            _open_item_rows(statement),
        ]
    )


def _account(statement: Statement) -> list[str]:
    rows = [summary_row("Opening balance", statement.opening_balance)]
    rows += [entry_row(entry.day, entry.kind, entry.reference, entry.amount, entry.balance) for entry in statement.entries]
    rows.append(summary_row("Closing balance", statement.closing_balance))
    return rows


def _open_item_rows(statement: Statement) -> list[str]:
    if not statement.open_items:
        return []
    return ["Open invoices"] + [
        open_item_row(item.invoice_number, item.due_date, item.open_amount) for item in statement.open_items
    ]


def render_statement_letter(statement: Statement, customer: Customer, summary: AccountSummary | None = None) -> str:
    """Return the statement as a letter to a customer.

    The letter has the postal address of the customer, the statement itself,
    and a closing line. When invoices are open it says how much is overdue,
    if the account summary of the end day is given.
    """
    address = two_columns([customer.name, *customer.address.format_lines()], [f"Statement date: {statement.end.isoformat()}"])
    greeting = [f"Dear {customer.name},", "please find the statement of your account below."]
    closing = []
    if summary is not None and summary.overdue_total > 0:
        closing.append(f"Of the open invoices, {format_amount(summary.overdue_total)} is past its due date. Please pay it soon.")
    closing.append("Thank you for your business.")
    return join_sections([address, greeting, [render_statement(statement)], wrap(" ".join(closing))])


def render_statement_summary(statement: Statement) -> str:
    """Return a statement in short: the period, the money in and out, and the balances.

    Money out is the invoices. Money in is the payments and credit notes.
    """
    invoiced = sum((entry.amount for entry in statement.entries if entry.kind == INVOICE), Decimal("0.00"))
    received = -sum((entry.amount for entry in statement.entries if entry.kind != INVOICE), Decimal("0.00"))
    pairs = [
        ("Opening balance", format_amount(statement.opening_balance)),
        ("Invoiced", format_amount(invoiced)),
        ("Paid and credited", format_amount(received)),
        ("Closing balance", format_amount(statement.closing_balance)),
        ("Open invoices", str(len(statement.open_items))),
    ]
    heading = [f"Statement {statement.customer_id} from {statement.start.isoformat()} to {statement.end.isoformat()}"]
    return join_sections([heading, key_value_rows(pairs)])


def render_payment_receipt(payment: Payment, allocations: Iterable[Allocation]) -> str:
    """Return a receipt for a payment: who paid, how, how much, and the invoices it settled.

    What the allocations do not cover stays with the customer as credit.
    """
    allocations = list(allocations)
    header = [
        f"Receipt for payment of {format_amount(payment.amount)}",
        f"Received: {payment.received_on.isoformat()}",
        f"Customer: {payment.customer_id}",
        f"Method: {payment.method.value}",
    ]
    if payment.reference:
        header.append(f"Reference: {payment.reference}")
    applied = sum((allocation.amount for allocation in allocations), Decimal("0.00"))
    rows = [[allocation.invoice_number, format_amount(allocation.amount)] for allocation in allocations]
    body = text_table(["Invoice", "Paid"], rows, right_aligned={1}) if rows else ["No invoice was open"]
    footer = [f"On account: {format_amount(payment.amount - applied)}"] if payment.amount > applied else []
    return join_sections([header, body, footer])


def render_account_history(events: Iterable[LedgerEvent], customer_id: str) -> str:
    """Return the audit trail of a customer as a table in the order given, with a heading."""
    rows = [[event.day.isoformat(), event.kind, event.reference, format_amount(event.amount)] for event in events]
    if not rows:
        return join_sections([[f"Account history of {customer_id}"], ["Nothing recorded"]])
    return join_sections(
        [[f"Account history of {customer_id}"], text_table(["Day", "Kind", "Reference", "Amount"], rows, right_aligned={3})]
    )


def render_full_statement(statement: Statement, summary: AccountSummary) -> str:
    """Return the statement followed by the state of the account on its last day.

    The account lines show the balance, what is open, what is overdue and
    the credit the customer has on account.
    """
    pairs = [
        ("Balance", format_amount(summary.balance)),
        ("Open invoices", format_amount(summary.open_total)),
        ("Overdue", format_amount(summary.overdue_total)),
        ("Credit on account", format_amount(summary.unapplied_credit)),
    ]
    return join_sections([[render_statement(statement)], ["Account", *indent(key_value_rows(pairs))]])


def render_statements(statements: Iterable[Statement], separator: str = "\f") -> str:
    """Return many statements as one text, each starting on a new page.

    The pages are joined with the separator, a form feed by default, so a
    printer starts a new sheet for each customer. An empty run gives an empty text.
    """
    return separator.join(render_statement(statement) for statement in statements)


def render_customer_card(customer: Customer) -> str:
    """Return a customer as a card: name and ID, postal address, contact data and what the tier gives.

    Lines for data the customer does not have, such as the email or the VAT ID, are left out.
    """
    heading = [f"{customer.name} ({customer.customer_id})"]
    contact = []
    if customer.email:
        contact.append(f"Email: {customer.email}")
    if customer.vat_id:
        contact.append(f"VAT ID: {customer.vat_id}")
    if customer.tax_exempt:
        contact.append("Tax exempt")
    terms = [
        f"Tier: {customer.tier.value} ({tier_benefits(customer.tier)})",
        f"Credit limit: {format_amount(credit_limit_for(customer))}" + (" (own limit)" if customer.credit_limit is not None else ""),
    ]
    return join_sections([heading, customer.address.format_lines(), contact, terms])


COLUMN_LABELS = ("Current", "1-30", "31-60", "61-90", "Over 90", "Total")


def render_aging_report(report: AgingReport) -> str:
    """Return the aging report as a table: one row per customer and a total row.

    A report without rows shows the header and the total row only.
    """
    title = [f"Aging report on {report.on.isoformat()}"]
    table = [report_header("Customer", COLUMN_LABELS)]
    table += [report_row(row.customer_name, _amounts(row)) for row in report.rows]
    table.append(report_row("Total", _amounts(report.totals)))
    return join_sections([title, table])


def render_revenue_report(report: RevenueReport) -> str:
    """Return the revenue report as a table by tax category, with a total row."""
    rows = [[row.category.value, format_amount(row.invoiced), format_amount(row.credited), format_amount(row.net)] for row in report.rows]
    rows.append(["Total", format_amount(report.invoiced), format_amount(report.credited), format_amount(report.net)])
    return join_sections(
        [
            [f"Revenue from {report.start.isoformat()} to {report.end.isoformat()}"],
            text_table(["Category", "Invoiced", "Credited", "Net"], rows, right_aligned={1, 2, 3}),
        ]
    )


def render_period_revenue(periods: Iterable[PeriodRevenue], title: str) -> str:
    """Return the revenue of months or quarters as a table under a title, with a total row."""
    periods = list(periods)
    rows = [[p.label, format_amount(p.invoiced), format_amount(p.credited), format_amount(p.net)] for p in periods]
    invoiced = sum(p.invoiced for p in periods)
    credited = sum(p.credited for p in periods)
    rows.append(["Total", format_amount(invoiced), format_amount(credited), format_amount(invoiced - credited)])
    return join_sections([[title], text_table(["Period", "Invoiced", "Credited", "Net"], rows, right_aligned={1, 2, 3})])


def render_customer_revenue(rows: Iterable[CustomerRevenue], title: str = "Revenue by customer") -> str:
    """Return revenue per customer as a table in the order given, with a share of the total net in percent."""
    rows = list(rows)
    total = sum(row.net for row in rows)
    cells = [
        [row.customer_id, row.customer_name, format_amount(row.net), _share(row.net, total)]
        for row in rows
    ]
    return join_sections([[title], text_table(["ID", "Customer", "Net", "Share"], cells, right_aligned={2, 3})])


def render_tax_report(report: TaxReport) -> str:
    """Return the tax report as a table by jurisdiction and category, then the totals and the untaxed sales."""
    rows = [
        [row.jurisdiction, row.category.value, format_percent(row.rate), format_amount(row.taxable_amount), format_amount(row.tax)]
        for row in report.rows
    ]
    rows.append(["Total", "", "", format_amount(report.total_taxable), format_amount(report.total_tax)])
    untaxed = key_value_rows(
        [("Zero-rated sales", format_amount(report.zero_rated_net)), ("Tax exempt sales", format_amount(report.exempt_net))]
    )
    return join_sections(
        [
            [f"Tax from {report.start.isoformat()} to {report.end.isoformat()}"],
            text_table(["Jurisdiction", "Category", "Rate", "Taxable", "Tax"], rows, right_aligned={2, 3, 4}),
            untaxed,
        ]
    )


def render_cash_report(report: CashReport) -> str:
    """Return the payments of a period as a table by method, with the fees and what the business keeps."""
    rows = [
        [row.method.value, str(row.payments), format_amount(row.amount), format_amount(row.fees), format_amount(row.net)]
        for row in report.rows
    ]
    rows.append(["Total", str(sum(row.payments for row in report.rows)), format_amount(report.amount), format_amount(report.fees), format_amount(report.net)])
    return join_sections(
        [
            [f"Payments from {report.start.isoformat()} to {report.end.isoformat()}"],
            text_table(["Method", "Payments", "Amount", "Fees", "Net"], rows, right_aligned={1, 2, 3, 4}),
        ]
    )


def render_subscription_summary(summary: SubscriptionSummary) -> str:
    """Return the subscriptions of a day: status counts, recurring revenue and a table by plan."""
    counts = key_value_rows(
        [
            ("Active", str(summary.active)),
            ("Paused", str(summary.paused)),
            ("Cancelled", str(summary.cancelled)),
            ("Monthly recurring revenue", format_amount(summary.monthly_recurring_revenue)),
            ("Annual recurring revenue", format_amount(summary.annual_recurring_revenue)),
        ]
    )
    plans = [[plan.plan_code, str(plan.subscriptions), format_amount(plan.monthly)] for plan in summary.plans]
    return join_sections(
        [
            [f"Subscriptions on {summary.on.isoformat()}"],
            counts,
            text_table(["Plan", "Subscriptions", "Monthly"], plans, right_aligned={1, 2}) if plans else [],
        ]
    )


def render_account_summary(summary: AccountSummary) -> str:
    """Return the account of a customer as label and value lines."""
    pairs = [
        ("Balance", format_amount(summary.balance)),
        ("Open invoices", format_amount(summary.open_total)),
        ("Overdue", format_amount(summary.overdue_total)),
        ("Unapplied credit", format_amount(summary.unapplied_credit)),
        ("Oldest open invoice", plural(summary.oldest_open_days, "day") if summary.oldest_open_days is not None else "none"),
        ("Last payment", summary.last_payment_on.isoformat() if summary.last_payment_on else "none"),
        ("Average days to pay", str(summary.average_days_to_pay) if summary.average_days_to_pay is not None else "unknown"),
    ]
    return join_sections([[f"Account {summary.customer_id} on {summary.on.isoformat()}"], key_value_rows(pairs)])


def render_ledger_events(events: Iterable[LedgerEvent]) -> str:
    """Return the audit trail as a table in the order given. An empty trail says so."""
    rows = [[event.day.isoformat(), event.kind, event.reference, event.customer_id, format_amount(event.amount)] for event in events]
    if not rows:
        return "No ledger events"
    return "\n".join(text_table(["Day", "Kind", "Reference", "Customer", "Amount"], rows, right_aligned={4}))


def _amounts(row: AgingRow) -> list:
    return [row.current, row.days_1_30, row.days_31_60, row.days_61_90, row.over_90, row.total]


def _share(amount, total) -> str:
    if total <= 0:
        return "-"
    return f"{amount * 100 / total:.1f}%"


def render_order_backlog(rows: Iterable[BacklogRow]) -> str:
    """Return what is left to ship per order status as a table, with a total row."""
    rows = list(rows)
    cells = [[row.status.value, str(row.orders), str(row.unshipped_units), format_amount(row.unshipped_value)] for row in rows]
    cells.append(["Total", str(sum(r.orders for r in rows)), str(sum(r.unshipped_units for r in rows)), format_amount(sum((r.unshipped_value for r in rows), Decimal("0.00")))])
    return join_sections([["Order backlog"], text_table(["Status", "Orders", "Units", "Value"], cells, right_aligned={1, 2, 3})])


def render_payment_behavior(rows: Iterable[PaymentBehavior]) -> str:
    """Return how customers pay as a table, the slowest payer first as given."""
    cells = [[r.customer_id, r.customer_name, str(r.settled), str(r.average_days), f"{r.late_share * 100:.0f}%"] for r in rows]
    return join_sections([["Payment behavior"], text_table(["ID", "Customer", "Settled", "Avg days", "Late"], cells, right_aligned={2, 3, 4})])


def render_aging_detail(details: Iterable[AgingDetail], on: date) -> str:
    """Return the open invoices behind the aging report as a table, the most overdue first as given."""
    cells = [
        [d.invoice_number, d.customer_id, d.due_date.isoformat(), str(d.days_overdue), format_amount(d.open_amount), d.bucket.value]
        for d in details
    ]
    return join_sections([[f"Open invoices on {on.isoformat()}"], text_table(["Invoice", "Customer", "Due", "Days", "Open", "Bucket"], cells, right_aligned={3, 4})])


def render_invoice_statistics(stats: InvoiceStatistics) -> str:
    """Return the invoice statistics of a period as label and value lines."""
    pairs = [
        ("Invoices", str(stats.count)),
        ("Total net", format_amount(stats.total)),
        ("Average", format_amount(stats.average)),
        ("Median", format_amount(stats.median)),
        ("Largest", format_amount(stats.largest)),
        ("Smallest", format_amount(stats.smallest)),
    ]
    return join_sections([["Invoice statistics"], key_value_rows(pairs)])


def render_vat_return(figures: VatReturn) -> str:
    """Return the figures of a tax return as label and value lines."""
    pairs = [
        ("Standard-rated sales", format_amount(figures.standard_net)),
        ("Reduced-rated sales", format_amount(figures.reduced_net)),
        ("Zero-rated sales", format_amount(figures.zero_rated_net)),
        ("Tax exempt sales", format_amount(figures.exempt_net)),
        ("Reverse charge sales", format_amount(figures.reverse_charge_net)),
        ("Output tax", format_amount(figures.output_tax)),
    ]
    heading = f"Tax return {figures.jurisdiction} from {figures.start.isoformat()} to {figures.end.isoformat()}"
    return join_sections([[heading], key_value_rows(pairs)])


def render_renewal_forecast(months: Iterable[ForecastMonth]) -> str:
    """Return the expected billing per month as a table, with a total row."""
    months = list(months)
    cells = [[m.label, str(m.renewals), format_amount(m.expected)] for m in months]
    cells.append(["Total", str(sum(m.renewals for m in months)), format_amount(sum((m.expected for m in months), Decimal("0.00")))])
    return join_sections([["Renewal forecast"], text_table(["Month", "Renewals", "Expected"], cells, right_aligned={1, 2})])


def render_mrr_movement(movement: MrrMovement) -> str:
    """Return the movement of recurring revenue as label and value lines, with signs."""
    pairs = [("New", signed(movement.new)), ("Lost", signed(-movement.lost)), ("Net", signed(movement.net))]
    return join_sections([["Monthly recurring revenue movement"], key_value_rows(pairs)])


def render_tier_recommendations(rows: Iterable[TierRecommendation]) -> str:
    """Return the tier each customer has earned as a table, with the change that would follow."""
    cells = [
        [r.customer_id, r.customer_name, r.current_tier.value, format_amount(r.spend), r.recommended_tier.value, r.change]
        for r in rows
    ]
    return join_sections([["Tier recommendations"], text_table(["ID", "Customer", "Tier", "Spend", "Earned", "Change"], cells, right_aligned={3})])


def render_revenue_chart(periods: Iterable[PeriodRevenue], title: str = "Net revenue") -> str:
    """Return the net revenue of months or quarters as a bar chart, the longest bar for the highest net."""
    periods = list(periods)
    return join_sections([[title], bar_chart([(period.label, period.net) for period in periods])])


def render_dashboard(figures: Dashboard) -> str:
    """Return the key figures of a business as label and value lines."""
    share = "none open" if figures.overdue_share is None else f"{figures.overdue_share * 100:.1f}%"
    pairs = [
        ("Revenue this month", format_amount(figures.revenue_to_date)),
        ("Credited this month", format_amount(figures.credited_to_date)),
        ("Net revenue", format_amount(figures.net_revenue_to_date)),
        ("Cash received", format_amount(figures.cash_received_to_date)),
        ("Open invoices", format_amount(figures.open_total)),
        ("Overdue share", share),
        ("Reminders due", str(figures.reminders_due)),
        ("Monthly recurring revenue", format_amount(figures.monthly_recurring_revenue)),
        ("Units to ship", str(figures.backlog_units)),
    ]
    return join_sections([[f"Dashboard on {figures.on.isoformat()}"], key_value_rows(pairs)])


def render_findings(findings: Iterable[LedgerFinding]) -> str:
    """Return the findings of a ledger check as a table. No findings says so."""
    rows = [[finding.kind, finding.reference, finding.message] for finding in findings]
    if not rows:
        return "No findings"
    return "\n".join(text_table(["Check", "Reference", "Message"], rows))


def render_month_end(summary: MonthEnd) -> str:
    """Return what a month end close did, in short lines, followed by the findings."""
    pairs = [
        ("Statements", str(len(summary.statements))),
        ("Reminders sent", str(len(summary.reminders))),
        ("Reminder fees", format_amount(sum((r.fee for r in summary.reminders), Decimal("0.00")))),
        ("Net revenue", format_amount(summary.revenue.net)),
        ("Findings", str(len(summary.findings))),
    ]
    heading = f"Month end {summary.period.start:%Y-%m}"
    return join_sections([[heading], key_value_rows(pairs), [render_findings(summary.findings)] if summary.findings else []])


def render_payment_plan(plan: Iterable[PlannedPayment], invoice_number: str, on: date) -> str:
    """Return a payment plan as a table of due dates, amounts and what is paid, with its status on a day."""
    plan = list(plan)
    if not plan:
        return f"Invoice {invoice_number} has no payment plan"
    rows = [
        [str(item.number), item.due_date.isoformat(), format_amount(item.amount), format_amount(item.paid), "paid" if item.is_settled else "open"]
        for item in plan
    ]
    return join_sections(
        [
            [f"Payment plan of invoice {invoice_number}"],
            text_table(["No.", "Due", "Amount", "Paid", "State"], rows, right_aligned={2, 3}),
            [f"Status on {on.isoformat()}: {plan_status(plan, on)}"],
        ]
    )


def render_reconciliation(result: Reconciliation) -> str:
    """Return the result of matching payments: the matches as a table, then the payments a person has to decide on."""
    matches = [
        [match.payment.customer_id, format_amount(match.payment.amount), match.invoice_number, match.reason] for match in result.matched
    ]
    sections = [["Payment matching"]]
    sections.append(text_table(["Customer", "Amount", "Invoice", "Matched by"], matches, right_aligned={1}) if matches else ["No matches"])
    for title, payments in (("Ambiguous", result.ambiguous), ("Unmatched", result.unmatched)):
        if payments:
            sections.append([f"{title}: " + ", ".join(f"{p.customer_id} {format_amount(p.amount)}" for p in payments)])
    return join_sections(sections)


def render_direct_debit_run(payments: Iterable[Payment], on: date) -> str:
    """Return the payments collected by a direct debit run as a table, with the total."""
    payments = list(payments)
    if not payments:
        return join_sections([[f"Direct debit run on {on.isoformat()}"], ["Nothing collected"]])
    rows = [[p.customer_id, p.invoice_number, format_amount(p.amount), p.reference] for p in payments]
    total = sum((p.amount for p in payments), Decimal("0.00"))
    return join_sections(
        [
            [f"Direct debit run on {on.isoformat()}"],
            text_table(["Customer", "Invoice", "Amount", "Reference"], rows, right_aligned={2}),
            [f"{plural(len(payments), 'collection')}, total {format_amount(total)}"],
        ]
    )


def render_group_revenue(rows: Iterable[GroupRevenue], title: str, key_label: str = "Group") -> str:
    """Return the revenue of groups, such as countries or tiers, as a table in the order given, with a total row."""
    rows = list(rows)
    cells = [[row.key, str(row.customers), format_amount(row.invoiced), format_amount(row.credited), format_amount(row.net)] for row in rows]
    cells.append(
        [
            "Total",
            str(sum(row.customers for row in rows)),
            format_amount(sum((row.invoiced for row in rows), Decimal("0.00"))),
            format_amount(sum((row.credited for row in rows), Decimal("0.00"))),
            format_amount(sum((row.net for row in rows), Decimal("0.00"))),
        ]
    )
    return join_sections([[title], text_table([key_label, "Customers", "Invoiced", "Credited", "Net"], cells, right_aligned={1, 2, 3, 4})])


def render_top_debtors(debtors: Iterable[Debtor], on: date) -> str:
    """Return the customers who owe the most as a table in the order given."""
    cells = [
        [d.customer_id, d.customer_name, format_amount(d.open_amount), format_amount(d.overdue_amount), d.oldest_due.isoformat()]
        for d in debtors
    ]
    if not cells:
        return join_sections([[f"Debtors on {on.isoformat()}"], ["Nobody owes anything"]])
    return join_sections(
        [[f"Debtors on {on.isoformat()}"], text_table(["ID", "Customer", "Open", "Overdue", "Oldest due"], cells, right_aligned={2, 3})]
    )


def render_coupon_usage(rows: Iterable[tuple[str, int, int | None]]) -> str:
    """Return how often coupons were redeemed as a table in the order given. A coupon without a limit shows a dash."""
    cells = [[code, str(used), "-" if limit is None else str(limit)] for code, used, limit in rows]
    if not cells:
        return "No coupons"
    return "\n".join(text_table(["Coupon", "Redeemed", "Limit"], cells, right_aligned={1, 2}))


def render_subscription(overview: SubscriptionOverview) -> str:
    """Return the state of a subscription as label and value lines."""
    pairs = [
        ("Plan", overview.plan_code),
        ("Status", overview.status.value),
        ("Seats", str(overview.seats)),
        ("Add-ons", ", ".join(overview.add_on_codes) or "none"),
        ("Billing period", f"{overview.period_start.isoformat()} to {overview.period_end.isoformat()}"),
        ("Next renewal", overview.next_renewal.isoformat()),
        ("Renewals billed", str(overview.renewals)),
        ("Period price", format_amount(overview.period_price)),
    ]
    if overview.in_trial:
        pairs.append(("Trial", "running"))
    if overview.scheduled_end is not None:
        pairs.append(("Ends on", overview.scheduled_end.isoformat()))
    return join_sections([[f"Subscription {overview.reference}"], key_value_rows(pairs)])


def render_recognition_schedule(schedule: Iterable[tuple[str, Decimal]]) -> str:
    """Return the monthly revenue recognition of a billing period as a table with a total row. An empty schedule says so."""
    schedule = list(schedule)
    if not schedule:
        return "Nothing to recognize"
    rows = [[month, format_amount(amount)] for month, amount in schedule]
    rows.append(["Total", format_amount(sum((amount for _, amount in schedule), Decimal("0.00")))])
    return "\n".join(text_table(["Month", "Revenue"], rows, right_aligned={1}))


def render_tax_table(table: TaxTable, jurisdictions: Iterable[str] | None = None) -> str:
    """Return the rates of a tax table as a table, sorted by jurisdiction.

    jurisdictions limits the table to some keys. Unknown keys are left out.
    """
    wanted = {key.strip().upper() for key in jurisdictions} if jurisdictions is not None else None
    rows = []
    for key in table.jurisdictions():
        if wanted is not None and key not in wanted:
            continue
        rates = table.history(key)[0][1]
        rows.append([key, jurisdiction_name(key), format_percent(rates.standard), format_percent(rates.reduced)])
    if not rows:
        return "No jurisdictions"
    return "\n".join(text_table(["Key", "Name", "Standard", "Reduced"], rows, right_aligned={2, 3}))
