"""The tax report: tax charged and taken back in a period, by jurisdiction and category."""

from dataclasses import dataclass
from datetime import date
from decimal import Decimal

from invoicing.core.dates import ReportPeriod
from invoicing.core.money import ZERO, sum_amounts
from invoicing.customers.customer import Customer
from invoicing.documents.totals import net_by_category
from invoicing.payments.ledger import Ledger
from invoicing.tax.category import TaxCategory
from invoicing.tax.table import TaxTable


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
