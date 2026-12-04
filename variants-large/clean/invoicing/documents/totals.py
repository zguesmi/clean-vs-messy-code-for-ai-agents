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

from invoicing.core.money import ZERO, allocate_amount, format_amount, format_percent, sum_amounts
from invoicing.customers.customer import Customer
from invoicing.discounts.coupons import Coupon
from invoicing.discounts.tiers import tier_discount
from invoicing.documents.line_item import LineItem
from invoicing.documents.lines import lines_subtotal, subtotals_by_category
from invoicing.tax.calculation import TaxLine, effective_rate, net_from_gross, split_net, tax_lines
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
    def discount_share(self) -> Decimal:
        """The discounts as a fraction of the subtotal, to four decimals. Zero for a subtotal of zero."""
        if self.subtotal <= 0:
            return ZERO
        return (self.discount_total / self.subtotal).quantize(Decimal("0.0001"))

    @property
    def tax_share(self) -> Decimal:
        """The tax as a fraction of the total, to four decimals. Zero for a total of zero."""
        if self.total <= 0:
            return ZERO
        return (self.tax / self.total).quantize(Decimal("0.0001"))

    @property
    def is_empty(self) -> bool:
        """True when the document has no value at all."""
        return not self.subtotal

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


@dataclass(frozen=True)
class LineNet:
    """What one line is worth after its share of the document discounts, before tax."""

    line: LineItem
    discount: Decimal
    net: Decimal


@dataclass(frozen=True)
class TotalsDifference:
    """How the totals of one document differ from the totals of another. Positive means the second is higher."""

    subtotal: Decimal
    discount_total: Decimal
    tax: Decimal
    total: Decimal


def net_lines(line_items: Sequence[LineItem], totals: InvoiceTotals) -> tuple[LineNet, ...]:
    """Share the discounts of a document over its lines, in proportion to the line totals.

    The shares are in whole cents and add up to the discount of the
    document, so the nets of all lines add up to the net of the document.
    Documents without any line value share nothing.
    """
    if not line_items:
        return ()
    weights = [item.total for item in line_items]
    if not any(weights) or not totals.discount_total:
        return tuple(LineNet(item, ZERO, item.total) for item in line_items)
    discounts = allocate_amount(totals.discount_total, weights)
    return tuple(LineNet(item, discount, item.total - discount) for item, discount in zip(line_items, discounts))


def compare_totals(before: InvoiceTotals, after: InvoiceTotals) -> TotalsDifference:
    """Return the differences of two sets of totals, after less before.

    A quote that turns into an order, or an order that turns into invoices,
    uses it to show what changed.
    """
    return TotalsDifference(
        after.subtotal - before.subtotal,
        after.discount_total - before.discount_total,
        after.tax - before.tax,
        after.total - before.total,
    )


def calculation_steps(totals: InvoiceTotals, customer: Customer | None = None, coupon: Coupon | None = None) -> tuple[str, ...]:
    """Explain how a document total came about, one step per line, in the order of the calculation.

    Support staff use it to answer "how did you get this amount". The steps
    are the subtotal, the tier discount, the coupon, the tax lines and the
    total. Steps that changed nothing are left out.
    """
    steps = [f"Subtotal of the lines: {format_amount(totals.subtotal)}"]
    if totals.tier_discount:
        who = f"{customer.tier.value} tier" if customer is not None else "tier"
        steps.append(f"Less {who} discount: {format_amount(totals.tier_discount)}")
    if totals.coupon_discount:
        name = f"coupon {coupon.code}" if coupon is not None else "coupon"
        steps.append(f"Less {name}: {format_amount(totals.coupon_discount)}")
    steps.append(f"Net after discounts: {format_amount(totals.net)}")
    for line in totals.tax_lines:
        steps.append(
            f"Plus {line.category.value} tax {format_percent(line.rate)} on {format_amount(line.taxable_amount)}: {format_amount(line.tax)}"
        )
    steps.append(f"Total: {format_amount(totals.total)}")
    return tuple(steps)


def totals_to_dict(totals: InvoiceTotals) -> dict[str, object]:
    """Return totals as a dict of amounts as text, with the tax lines as a list of dicts."""
    return {
        "subtotal": str(totals.subtotal),
        "tier_discount": str(totals.tier_discount),
        "coupon_discount": str(totals.coupon_discount),
        "net": str(totals.net),
        "tax_lines": [
            {
                "category": line.category.value,
                "rate": str(line.rate),
                "taxable_amount": str(line.taxable_amount),
                "tax": str(line.tax),
            }
            for line in totals.tax_lines
        ],
        "tax": str(totals.tax),
        "total": str(totals.total),
    }


def tax_by_category(totals: InvoiceTotals) -> dict[TaxCategory, Decimal]:
    """Return the tax of each category of a document, in the order of its tax lines."""
    return {line.category: line.tax for line in totals.tax_lines}


def calculate_totals_from_gross(
    line_items: Sequence[LineItem],
    customer: Customer | None,
    coupon: Coupon | None,
    tax_table: TaxTable,
    on: date | None = None,
) -> InvoiceTotals:
    """Return the totals of lines whose unit prices include tax.

    Shops that show prices with tax use it. Each unit price is turned into a
    net price at the rate of the line's tax category, rounded to cents, and
    the lines then go through calculate_totals. A document without tax, such
    as one for a tax exempt customer, keeps the prices as they are.
    The tax on the result can differ from the tax inside the gross prices by a cent, because the tax
    is worked out again on the whole document.
    """
    rates = tax_rates_for(customer, tax_table, on)
    if rates is None:
        return calculate_totals(line_items, customer, coupon, tax_table, on)
    net_lines_ = [item.with_unit_price(net_from_gross(item.unit_price, rates.rate_for(item.tax_category))) for item in line_items]
    return calculate_totals(net_lines_, customer, coupon, tax_table, on)
