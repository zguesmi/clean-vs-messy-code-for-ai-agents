"""Plain-text rendering of the aging report."""

from invoicing.reporting.aging import AgingReport, AgingRow
from invoicing.rendering import layout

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


def _amounts(row: AgingRow) -> list:
    return [row.current, row.days_1_30, row.days_31_60, row.days_61_90, row.over_90, row.total]
