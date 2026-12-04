"""CSV export of reports."""

import csv
import io

from invoicing.reporting.aging import AgingReport
from invoicing.reporting.revenue import RevenueReport
from invoicing.reporting.statement import Statement
from invoicing.reporting.tax_report import TaxReport

TOTAL = "TOTAL"


def report_to_csv(report: AgingReport | RevenueReport | TaxReport | Statement) -> str:
    """Return a report as CSV text with a header row and one line per row.

    Aging, revenue and tax reports end with a TOTAL row. A statement starts
    with its opening balance and ends with its closing balance. Lines end
    with a line feed. Amounts have two decimals.

    Raises:
        TypeError: If report is not one of the four report types.
    """
    if isinstance(report, AgingReport):
        rows = _aging_rows(report)
    elif isinstance(report, RevenueReport):
        rows = _revenue_rows(report)
    elif isinstance(report, TaxReport):
        rows = _tax_rows(report)
    elif isinstance(report, Statement):
        rows = _statement_rows(report)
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
