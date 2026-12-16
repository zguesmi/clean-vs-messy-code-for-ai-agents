"""CSV export of reports."""

import csv
import dataclasses
import io

from invoicing.reporting.aging import AgingDetail, AgingReport, Debtor
from invoicing.reporting.deferred import SubscriptionSummary
from invoicing.reporting.revenue import (
    BacklogRow,
    CashReport,
    CustomerRevenue,
    Dashboard,
    GroupRevenue,
    InvoiceStatistics,
    PeriodRevenue,
    RevenueReport,
    SkuRevenue,
    TierRecommendation,
)
from invoicing.reporting.statement import AccountSummary, Statement
from invoicing.reporting.tax_report import ConsumerSalesRow, ReverseChargeRow, TaxReport, VatReturn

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
