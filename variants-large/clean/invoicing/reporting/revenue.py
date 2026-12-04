"""Revenue reports: what was invoiced, credited and paid in a period, before tax."""

from collections.abc import Iterable
from dataclasses import dataclass
from datetime import date, timedelta
from decimal import Decimal

from invoicing.core.dates import ReportPeriod, add_months, months_of_year, quarter_label, quarters_of_year
from invoicing.core.money import ZERO, average_amount, median_amount, percent_rate, sum_amounts
from invoicing.customers.customer import CustomerTier
from invoicing.discounts.tiers import tier_for_spend
from invoicing.documents.lines import quantities_by_sku
from invoicing.documents.totals import net_by_category
from invoicing.invoices.invoice import Invoice
from invoicing.orders.order import Order
from invoicing.orders.status import OrderStatus
from invoicing.payments.dunning import reminders_due
from invoicing.payments.ledger import Ledger
from invoicing.reporting.aging import aging_report, overdue_share
from invoicing.reporting.deferred import monthly_recurring_revenue
from invoicing.payments.payment import PaymentMethod
from invoicing.tax.category import TaxCategory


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
