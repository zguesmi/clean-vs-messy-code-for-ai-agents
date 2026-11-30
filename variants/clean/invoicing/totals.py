"""Invoice totals: subtotal, discounts, tax, and the amount to pay.

The calculation runs in this order:

1. The subtotal is the sum of the line totals.
2. The customer's tier discount comes off the subtotal.
3. The coupon, if any, comes off what is left.
4. Tax is charged on what is left after both discounts. Zero-rated lines
   keep their full price. The discounts are spread over the other tax
   categories in proportion to each category's share of their subtotal.
"""

from collections.abc import Sequence
from dataclasses import dataclass
from decimal import Decimal

from invoicing.customer import Customer
from invoicing.discounts import Coupon, tier_discount
from invoicing.line_item import LineItem
from invoicing.money import ZERO, round_to_cents
from invoicing.tax import TaxCategory, TaxRates, TaxTable


@dataclass(frozen=True)
class TaxLine:
    """Tax charged on the goods of one tax category."""

    category: TaxCategory
    rate: Decimal
    taxable_amount: Decimal
    tax: Decimal


@dataclass(frozen=True)
class InvoiceTotals:
    """Breakdown of an invoice's amounts, each rounded to cents."""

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
        return sum((line.tax for line in self.tax_lines), ZERO)

    @property
    def total(self) -> Decimal:
        """Amount the customer pays."""
        return self.net + self.tax


def calculate_totals(
    line_items: Sequence[LineItem],
    customer: Customer | None,
    coupon: Coupon | None,
    tax_table: TaxTable,
) -> InvoiceTotals:
    subtotal = sum((item.total for item in line_items), ZERO)
    tier_amount = tier_discount(subtotal, customer)
    coupon_amount = coupon.discount_for(subtotal - tier_amount) if coupon else ZERO
    net = subtotal - tier_amount - coupon_amount
    rates = tax_rates_for(customer, tax_table)
    tax_lines = _tax_lines(line_items, subtotal, net, rates) if rates else ()
    return InvoiceTotals(subtotal, tier_amount, coupon_amount, tax_lines)


def tax_rates_for(customer: Customer | None, tax_table: TaxTable) -> TaxRates | None:
    """Rates to charge the customer, or None when the invoice carries no tax.

    Raise UnknownJurisdictionError for a taxable customer the table does not cover.
    """
    if customer is None or customer.tax_exempt:
        return None
    return tax_table.rates_for(customer.address)


def _tax_lines(
    line_items: Sequence[LineItem], subtotal: Decimal, net: Decimal, rates: TaxRates
) -> tuple[TaxLine, ...]:
    tax_lines = []
    for category, taxable_amount in _taxable_amounts(line_items, subtotal, net).items():
        rate = rates.rate_for(category)
        if rate > 0:
            tax = round_to_cents(taxable_amount * rate)
            tax_lines.append(TaxLine(category, rate, taxable_amount, tax))
    return tuple(tax_lines)


def _taxable_amounts(
    line_items: Sequence[LineItem], subtotal: Decimal, net: Decimal
) -> dict[TaxCategory, Decimal]:
    """Split net over the tax categories in proportion to their subtotals.

    Zero-rated lines keep their full price, and the other categories share
    what is left of net. Each share is rounded to cents. The last category
    takes what is left, so the shares add up.
    """
    category_subtotals = _subtotals_by_category(line_items)
    zero_rated = category_subtotals.pop(TaxCategory.ZERO, ZERO)
    subtotal -= zero_rated
    net -= zero_rated
    if subtotal == 0:
        return {}
    taxable_amounts = {}
    remaining = net
    last_category = list(category_subtotals)[-1]
    for category, category_subtotal in category_subtotals.items():
        if category is last_category:
            taxable_amounts[category] = remaining
        else:
            share = round_to_cents(net * category_subtotal / subtotal)
            taxable_amounts[category] = share
            remaining -= share
    return taxable_amounts


def _subtotals_by_category(line_items: Sequence[LineItem]) -> dict[TaxCategory, Decimal]:
    """Subtotal of each category that has lines, in TaxCategory order."""
    subtotals = {}
    for category in TaxCategory:
        lines = [item for item in line_items if item.tax_category is category]
        if lines:
            subtotals[category] = sum((item.total for item in lines), ZERO)
    return subtotals
