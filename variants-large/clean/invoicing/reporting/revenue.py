"""The revenue report: what was invoiced and credited in a period, before tax."""

from dataclasses import dataclass
from datetime import date
from decimal import Decimal

from invoicing.core.dates import ReportPeriod
from invoicing.core.money import ZERO, sum_amounts
from invoicing.documents.totals import net_by_category
from invoicing.invoices.invoice import Invoice
from invoicing.payments.ledger import Ledger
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


def _add(target: dict[TaxCategory, Decimal], amounts: dict[TaxCategory, Decimal]) -> None:
    for category, amount in amounts.items():
        target[category] = target.get(category, ZERO) + amount
