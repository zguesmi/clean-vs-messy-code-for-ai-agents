"""Plain-text rendering of reports: aging, revenue, tax, cash and subscriptions."""

from collections.abc import Iterable
from datetime import date
from decimal import Decimal

from invoicing.core.money import format_amount, format_percent
from invoicing.payments.allocation import PlannedPayment, Reconciliation, plan_status
from invoicing.payments.ledger import LedgerEvent
from invoicing.payments.payment import Payment
from invoicing.rendering import layout
from invoicing.tax.jurisdictions import jurisdiction_name
from invoicing.tax.table import TaxTable
from invoicing.reporting.aging import AgingDetail, Debtor, AgingReport, AgingRow, LedgerFinding, PaymentBehavior
from invoicing.reporting.deferred import ForecastMonth, MrrMovement, SubscriptionSummary
from invoicing.reporting.revenue import (
    BacklogRow,
    CashReport,
    CustomerRevenue,
    Dashboard,
    GroupRevenue,
    InvoiceStatistics,
    PeriodRevenue,
    RevenueReport,
    TierRecommendation,
)
from invoicing.reporting.statement import AccountSummary, MonthEnd
from invoicing.reporting.tax_report import TaxReport, VatReturn
from invoicing.subscriptions.subscription import SubscriptionOverview

COLUMN_LABELS = ("Current", "1-30", "31-60", "61-90", "Over 90", "Total")


def render_aging_report(report: AgingReport) -> str:
    """Return the aging report as a table: one row per customer and a total row.

    A report without rows shows the header and the total row only.
    """
    title = [f"Aging report on {report.on.isoformat()}"]
    table = [layout.report_header("Customer", COLUMN_LABELS)]
    table += [layout.report_row(row.customer_name, _amounts(row)) for row in report.rows]
    table.append(layout.report_row("Total", _amounts(report.totals)))
    return layout.join_sections([title, table])


def render_revenue_report(report: RevenueReport) -> str:
    """Return the revenue report as a table by tax category, with a total row."""
    rows = [[row.category.value, format_amount(row.invoiced), format_amount(row.credited), format_amount(row.net)] for row in report.rows]
    rows.append(["Total", format_amount(report.invoiced), format_amount(report.credited), format_amount(report.net)])
    return layout.join_sections(
        [
            [f"Revenue from {report.start.isoformat()} to {report.end.isoformat()}"],
            layout.table(["Category", "Invoiced", "Credited", "Net"], rows, right_aligned={1, 2, 3}),
        ]
    )


def render_period_revenue(periods: Iterable[PeriodRevenue], title: str) -> str:
    """Return the revenue of months or quarters as a table under a title, with a total row."""
    periods = list(periods)
    rows = [[p.label, format_amount(p.invoiced), format_amount(p.credited), format_amount(p.net)] for p in periods]
    invoiced = sum(p.invoiced for p in periods)
    credited = sum(p.credited for p in periods)
    rows.append(["Total", format_amount(invoiced), format_amount(credited), format_amount(invoiced - credited)])
    return layout.join_sections([[title], layout.table(["Period", "Invoiced", "Credited", "Net"], rows, right_aligned={1, 2, 3})])


def render_customer_revenue(rows: Iterable[CustomerRevenue], title: str = "Revenue by customer") -> str:
    """Return revenue per customer as a table in the order given, with a share of the total net in percent."""
    rows = list(rows)
    total = sum(row.net for row in rows)
    cells = [
        [row.customer_id, row.customer_name, format_amount(row.net), _share(row.net, total)]
        for row in rows
    ]
    return layout.join_sections([[title], layout.table(["ID", "Customer", "Net", "Share"], cells, right_aligned={2, 3})])


def render_tax_report(report: TaxReport) -> str:
    """Return the tax report as a table by jurisdiction and category, then the totals and the untaxed sales."""
    rows = [
        [row.jurisdiction, row.category.value, format_percent(row.rate), format_amount(row.taxable_amount), format_amount(row.tax)]
        for row in report.rows
    ]
    rows.append(["Total", "", "", format_amount(report.total_taxable), format_amount(report.total_tax)])
    untaxed = layout.key_value_rows(
        [("Zero-rated sales", format_amount(report.zero_rated_net)), ("Tax exempt sales", format_amount(report.exempt_net))]
    )
    return layout.join_sections(
        [
            [f"Tax from {report.start.isoformat()} to {report.end.isoformat()}"],
            layout.table(["Jurisdiction", "Category", "Rate", "Taxable", "Tax"], rows, right_aligned={2, 3, 4}),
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
    return layout.join_sections(
        [
            [f"Payments from {report.start.isoformat()} to {report.end.isoformat()}"],
            layout.table(["Method", "Payments", "Amount", "Fees", "Net"], rows, right_aligned={1, 2, 3, 4}),
        ]
    )


def render_subscription_summary(summary: SubscriptionSummary) -> str:
    """Return the subscriptions of a day: status counts, recurring revenue and a table by plan."""
    counts = layout.key_value_rows(
        [
            ("Active", str(summary.active)),
            ("Paused", str(summary.paused)),
            ("Cancelled", str(summary.cancelled)),
            ("Monthly recurring revenue", format_amount(summary.monthly_recurring_revenue)),
            ("Annual recurring revenue", format_amount(summary.annual_recurring_revenue)),
        ]
    )
    plans = [[plan.plan_code, str(plan.subscriptions), format_amount(plan.monthly)] for plan in summary.plans]
    return layout.join_sections(
        [
            [f"Subscriptions on {summary.on.isoformat()}"],
            counts,
            layout.table(["Plan", "Subscriptions", "Monthly"], plans, right_aligned={1, 2}) if plans else [],
        ]
    )


def render_account_summary(summary: AccountSummary) -> str:
    """Return the account of a customer as label and value lines."""
    pairs = [
        ("Balance", format_amount(summary.balance)),
        ("Open invoices", format_amount(summary.open_total)),
        ("Overdue", format_amount(summary.overdue_total)),
        ("Unapplied credit", format_amount(summary.unapplied_credit)),
        ("Oldest open invoice", layout.plural(summary.oldest_open_days, "day") if summary.oldest_open_days is not None else "none"),
        ("Last payment", summary.last_payment_on.isoformat() if summary.last_payment_on else "none"),
        ("Average days to pay", str(summary.average_days_to_pay) if summary.average_days_to_pay is not None else "unknown"),
    ]
    return layout.join_sections([[f"Account {summary.customer_id} on {summary.on.isoformat()}"], layout.key_value_rows(pairs)])


def render_ledger_events(events: Iterable[LedgerEvent]) -> str:
    """Return the audit trail as a table in the order given. An empty trail says so."""
    rows = [[event.day.isoformat(), event.kind, event.reference, event.customer_id, format_amount(event.amount)] for event in events]
    if not rows:
        return "No ledger events"
    return "\n".join(layout.table(["Day", "Kind", "Reference", "Customer", "Amount"], rows, right_aligned={4}))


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
    return layout.join_sections([["Order backlog"], layout.table(["Status", "Orders", "Units", "Value"], cells, right_aligned={1, 2, 3})])


def render_payment_behavior(rows: Iterable[PaymentBehavior]) -> str:
    """Return how customers pay as a table, the slowest payer first as given."""
    cells = [[r.customer_id, r.customer_name, str(r.settled), str(r.average_days), f"{r.late_share * 100:.0f}%"] for r in rows]
    return layout.join_sections([["Payment behavior"], layout.table(["ID", "Customer", "Settled", "Avg days", "Late"], cells, right_aligned={2, 3, 4})])


def render_aging_detail(details: Iterable[AgingDetail], on: date) -> str:
    """Return the open invoices behind the aging report as a table, the most overdue first as given."""
    cells = [
        [d.invoice_number, d.customer_id, d.due_date.isoformat(), str(d.days_overdue), format_amount(d.open_amount), d.bucket.value]
        for d in details
    ]
    return layout.join_sections([[f"Open invoices on {on.isoformat()}"], layout.table(["Invoice", "Customer", "Due", "Days", "Open", "Bucket"], cells, right_aligned={3, 4})])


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
    return layout.join_sections([["Invoice statistics"], layout.key_value_rows(pairs)])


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
    return layout.join_sections([[heading], layout.key_value_rows(pairs)])


def render_renewal_forecast(months: Iterable[ForecastMonth]) -> str:
    """Return the expected billing per month as a table, with a total row."""
    months = list(months)
    cells = [[m.label, str(m.renewals), format_amount(m.expected)] for m in months]
    cells.append(["Total", str(sum(m.renewals for m in months)), format_amount(sum((m.expected for m in months), Decimal("0.00")))])
    return layout.join_sections([["Renewal forecast"], layout.table(["Month", "Renewals", "Expected"], cells, right_aligned={1, 2})])


def render_mrr_movement(movement: MrrMovement) -> str:
    """Return the movement of recurring revenue as label and value lines, with signs."""
    pairs = [("New", layout.signed(movement.new)), ("Lost", layout.signed(-movement.lost)), ("Net", layout.signed(movement.net))]
    return layout.join_sections([["Monthly recurring revenue movement"], layout.key_value_rows(pairs)])


def render_tier_recommendations(rows: Iterable[TierRecommendation]) -> str:
    """Return the tier each customer has earned as a table, with the change that would follow."""
    cells = [
        [r.customer_id, r.customer_name, r.current_tier.value, format_amount(r.spend), r.recommended_tier.value, r.change]
        for r in rows
    ]
    return layout.join_sections([["Tier recommendations"], layout.table(["ID", "Customer", "Tier", "Spend", "Earned", "Change"], cells, right_aligned={3})])


def render_revenue_chart(periods: Iterable[PeriodRevenue], title: str = "Net revenue") -> str:
    """Return the net revenue of months or quarters as a bar chart, the longest bar for the highest net."""
    periods = list(periods)
    return layout.join_sections([[title], layout.bar_chart([(period.label, period.net) for period in periods])])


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
    return layout.join_sections([[f"Dashboard on {figures.on.isoformat()}"], layout.key_value_rows(pairs)])


def render_findings(findings: Iterable[LedgerFinding]) -> str:
    """Return the findings of a ledger check as a table. No findings says so."""
    rows = [[finding.kind, finding.reference, finding.message] for finding in findings]
    if not rows:
        return "No findings"
    return "\n".join(layout.table(["Check", "Reference", "Message"], rows))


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
    return layout.join_sections([[heading], layout.key_value_rows(pairs), [render_findings(summary.findings)] if summary.findings else []])


def render_payment_plan(plan: Iterable[PlannedPayment], invoice_number: str, on: date) -> str:
    """Return a payment plan as a table of due dates, amounts and what is paid, with its status on a day."""
    plan = list(plan)
    if not plan:
        return f"Invoice {invoice_number} has no payment plan"
    rows = [
        [str(item.number), item.due_date.isoformat(), format_amount(item.amount), format_amount(item.paid), "paid" if item.is_settled else "open"]
        for item in plan
    ]
    return layout.join_sections(
        [
            [f"Payment plan of invoice {invoice_number}"],
            layout.table(["No.", "Due", "Amount", "Paid", "State"], rows, right_aligned={2, 3}),
            [f"Status on {on.isoformat()}: {plan_status(plan, on)}"],
        ]
    )


def render_reconciliation(result: Reconciliation) -> str:
    """Return the result of matching payments: the matches as a table, then the payments a person has to decide on."""
    matches = [
        [match.payment.customer_id, format_amount(match.payment.amount), match.invoice_number, match.reason] for match in result.matched
    ]
    sections = [["Payment matching"]]
    sections.append(layout.table(["Customer", "Amount", "Invoice", "Matched by"], matches, right_aligned={1}) if matches else ["No matches"])
    for title, payments in (("Ambiguous", result.ambiguous), ("Unmatched", result.unmatched)):
        if payments:
            sections.append([f"{title}: " + ", ".join(f"{p.customer_id} {format_amount(p.amount)}" for p in payments)])
    return layout.join_sections(sections)


def render_direct_debit_run(payments: Iterable[Payment], on: date) -> str:
    """Return the payments collected by a direct debit run as a table, with the total."""
    payments = list(payments)
    if not payments:
        return layout.join_sections([[f"Direct debit run on {on.isoformat()}"], ["Nothing collected"]])
    rows = [[p.customer_id, p.invoice_number, format_amount(p.amount), p.reference] for p in payments]
    total = sum((p.amount for p in payments), Decimal("0.00"))
    return layout.join_sections(
        [
            [f"Direct debit run on {on.isoformat()}"],
            layout.table(["Customer", "Invoice", "Amount", "Reference"], rows, right_aligned={2}),
            [f"{layout.plural(len(payments), 'collection')}, total {format_amount(total)}"],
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
    return layout.join_sections([[title], layout.table([key_label, "Customers", "Invoiced", "Credited", "Net"], cells, right_aligned={1, 2, 3, 4})])


def render_top_debtors(debtors: Iterable[Debtor], on: date) -> str:
    """Return the customers who owe the most as a table in the order given."""
    cells = [
        [d.customer_id, d.customer_name, format_amount(d.open_amount), format_amount(d.overdue_amount), d.oldest_due.isoformat()]
        for d in debtors
    ]
    if not cells:
        return layout.join_sections([[f"Debtors on {on.isoformat()}"], ["Nobody owes anything"]])
    return layout.join_sections(
        [[f"Debtors on {on.isoformat()}"], layout.table(["ID", "Customer", "Open", "Overdue", "Oldest due"], cells, right_aligned={2, 3})]
    )


def render_coupon_usage(rows: Iterable[tuple[str, int, int | None]]) -> str:
    """Return how often coupons were redeemed as a table in the order given. A coupon without a limit shows a dash."""
    cells = [[code, str(used), "-" if limit is None else str(limit)] for code, used, limit in rows]
    if not cells:
        return "No coupons"
    return "\n".join(layout.table(["Coupon", "Redeemed", "Limit"], cells, right_aligned={1, 2}))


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
    return layout.join_sections([[f"Subscription {overview.reference}"], layout.key_value_rows(pairs)])


def render_recognition_schedule(schedule: Iterable[tuple[str, Decimal]]) -> str:
    """Return the monthly revenue recognition of a billing period as a table with a total row. An empty schedule says so."""
    schedule = list(schedule)
    if not schedule:
        return "Nothing to recognize"
    rows = [[month, format_amount(amount)] for month, amount in schedule]
    rows.append(["Total", format_amount(sum((amount for _, amount in schedule), Decimal("0.00")))])
    return "\n".join(layout.table(["Month", "Revenue"], rows, right_aligned={1}))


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
    return "\n".join(layout.table(["Key", "Name", "Standard", "Reduced"], rows, right_aligned={2, 3}))
