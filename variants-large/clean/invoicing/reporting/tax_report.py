"""The tax report: tax charged and taken back in a period, by jurisdiction and category."""

from dataclasses import dataclass
from datetime import date
from decimal import Decimal

from invoicing.core.dates import ReportPeriod, quarters_of_year
from invoicing.core.money import ZERO, sum_amounts
from invoicing.customers.customer import Customer
from invoicing.documents.totals import net_by_category
from invoicing.payments.ledger import Ledger
from invoicing.tax.category import TaxCategory
from invoicing.tax.table import EU_COUNTRIES, TaxTable
from invoicing.tax.taxable import TaxTreatment, tax_treatment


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
