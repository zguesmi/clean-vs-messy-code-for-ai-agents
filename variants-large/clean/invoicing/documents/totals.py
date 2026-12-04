"""Document totals: subtotal, discounts, tax, and the amount to pay.

The calculation runs in this order:

1. The subtotal is the sum of the line totals.
2. The customer's tier discount comes off the subtotal.
3. The coupon, if any, comes off what is left.
4. Tax is charged on what is left after both discounts. Zero-rated lines
   keep their full price. The discounts are spread over the other tax
   categories in proportion to each category's share of their subtotal.

calculate_totals is the only place that runs this calculation. Invoices,
credit notes, orders and renewal previews all call it.
"""

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date
from decimal import Decimal

from invoicing.core.money import ZERO, sum_amounts
from invoicing.customers.customer import Customer
from invoicing.discounts.coupons import Coupon
from invoicing.discounts.tiers import tier_discount
from invoicing.documents.line_item import LineItem
from invoicing.documents.lines import lines_subtotal, subtotals_by_category
from invoicing.tax.calculation import TaxLine, effective_rate, split_net, tax_lines
from invoicing.tax.category import TaxCategory
from invoicing.tax.rates import TaxRates
from invoicing.tax.table import TaxTable
from invoicing.tax.taxable import tax_rates_for


@dataclass(frozen=True)
class InvoiceTotals:
    """Breakdown of a document's amounts, each rounded to cents."""

    subtotal: Decimal
    tier_discount: Decimal
    coupon_discount: Decimal
    tax_lines: tuple[TaxLine, ...]

    @property
    def discount_total(self) -> Decimal:
        return self.tier_discount + self.coupon_discount

    @property
    def net(self) -> Decimal:
        """Subtotal after all discounts, before tax."""
        return self.subtotal - self.discount_total

    @property
    def tax(self) -> Decimal:
        return sum_amounts(line.tax for line in self.tax_lines)

    @property
    def total(self) -> Decimal:
        """Amount the customer pays."""
        return self.net + self.tax

    @property
    def effective_tax_rate(self) -> Decimal:
        """The tax as a fraction of the net. It is zero when the net is zero."""
        return effective_rate(self.tax, self.net)


def calculate_totals(
    line_items: Sequence[LineItem],
    customer: Customer | None,
    coupon: Coupon | None,
    tax_table: TaxTable,
    on: date | None = None,
) -> InvoiceTotals:
    """Return the totals of a list of lines for a customer.

    on is the day of the document. It picks the rates that were in force that
    day. None takes the rates the tax table was built with.

    Raise UnknownJurisdictionError if the customer is taxed and the table has
    no rates for the customer's address.
    """
    subtotal = lines_subtotal(line_items)
    tier_amount = tier_discount(subtotal, customer)
    coupon_amount = coupon.discount_for(subtotal - tier_amount) if coupon else ZERO
    net = subtotal - tier_amount - coupon_amount
    rates = tax_rates_for(customer, tax_table, on)
    lines = _tax_lines_for(line_items, net, rates)
    return InvoiceTotals(subtotal, tier_amount, coupon_amount, lines)


def net_by_category(line_items: Sequence[LineItem], totals: InvoiceTotals) -> dict[TaxCategory, Decimal]:
    """Return the net of a document split over its tax categories, in TaxCategory order.

    Reports use it to show revenue by category. It uses the same split as the tax.
    """
    amounts = split_net(subtotals_by_category(line_items), totals.net)
    return {category: amounts[category] for category in TaxCategory if category in amounts}


def _tax_lines_for(line_items: Sequence[LineItem], net: Decimal, rates: TaxRates | None) -> tuple[TaxLine, ...]:
    if rates is None:
        return ()
    return tax_lines(subtotals_by_category(line_items), net, rates)
