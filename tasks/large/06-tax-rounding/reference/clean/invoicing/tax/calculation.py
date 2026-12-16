"""Tax lines: the split of the net over tax categories and the tax on each share.

This module holds the one tax rule of the library. Every document that
carries tax gets its tax lines from tax_lines, through calculate_totals.
"""

from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from decimal import ROUND_HALF_EVEN, Decimal

from invoicing.core.money import CENT, ZERO, format_amount, format_percent, round_to_cents, sum_amounts
from invoicing.tax.category import TaxCategory
from invoicing.tax.rates import TaxRates


@dataclass(frozen=True)
class TaxLine:
    """Tax charged on the goods of one tax category."""

    category: TaxCategory
    rate: Decimal
    taxable_amount: Decimal
    tax: Decimal

    def label(self) -> str:
        """Return what the line is for, as documents print it: "Tax standard 19% on 100.00"."""
        return f"Tax {self.category.value} {format_percent(self.rate)} on {format_amount(self.taxable_amount)}"


def split_net(category_subtotals: Mapping[TaxCategory, Decimal], net: Decimal) -> dict[TaxCategory, Decimal]:
    """Split net over the tax categories in proportion to their subtotals.

    Zero-rated goods keep their full price, and the other categories share
    what is left of net. Each share is rounded to cents. The last category
    takes what is left, so the shares add up.

    Args:
        category_subtotals: Subtotal of each category that has lines, in
            TaxCategory order.
        net: The subtotal after all discounts.

    Returns:
        The taxable amount of each category in category_subtotals.
    """
    shared = dict(category_subtotals)
    zero_rated = shared.pop(TaxCategory.ZERO, ZERO)
    shared_subtotal = sum_amounts(shared.values())
    shared_net = net - zero_rated
    amounts = {TaxCategory.ZERO: zero_rated} if TaxCategory.ZERO in category_subtotals else {}
    if shared_subtotal == 0:
        return amounts
    remaining = shared_net
    last_category = list(shared)[-1]
    for category, category_subtotal in shared.items():
        if category is last_category:
            amounts[category] = remaining
        else:
            share = round_to_cents(shared_net * category_subtotal / shared_subtotal)
            amounts[category] = share
            remaining -= share
    return amounts


def tax_lines(
    category_subtotals: Mapping[TaxCategory, Decimal], net: Decimal, rates: TaxRates
) -> tuple[TaxLine, ...]:
    """Return the tax on each category that has a rate above zero.

    The tax on one category is its taxable amount times its rate, rounded to
    cents with ties rounded to the even cent.
    """
    lines = []
    for category, taxable_amount in split_net(category_subtotals, net).items():
        rate = rates.rate_for(category)
        if rate > 0:
            lines.append(TaxLine(category, rate, taxable_amount, round_tax(taxable_amount * rate)))
    return tuple(lines)


def round_tax(tax: Decimal) -> Decimal:
    """Round tax to cents with ties to the even cent: 0.285 becomes 0.28 and 0.275 becomes 0.28."""
    return tax.quantize(CENT, rounding=ROUND_HALF_EVEN)


def effective_rate(tax: Decimal, net: Decimal) -> Decimal:
    """Return the tax as a fraction of the net. A net of zero gives zero.

    Documents with several tax categories use it to show the rate they pay on average.
    """
    if net <= 0:
        return ZERO
    return tax / net


@dataclass(frozen=True)
class TaxSummary:
    """The tax lines of a document in short: what was taxed, the tax, and the average rate."""

    taxable: Decimal
    tax: Decimal

    @property
    def average_rate(self) -> Decimal:
        """The tax as a fraction of the taxable amount, zero when nothing is taxed."""
        return effective_rate(self.tax, self.taxable)


def tax_summary(lines: Iterable[TaxLine]) -> TaxSummary:
    """Add up tax lines."""
    lines = list(lines)
    return TaxSummary(sum_amounts(line.taxable_amount for line in lines), sum_amounts(line.tax for line in lines))


def merge_tax_lines(lines: Iterable[TaxLine]) -> tuple[TaxLine, ...]:
    """Join tax lines of the same category and rate into one line.

    The taxable amounts and the tax are added. The lines come back in the
    order of their first appearance. Use it to combine the tax lines of
    several documents.
    """
    merged: dict[tuple[TaxCategory, Decimal], TaxLine] = {}
    for line in lines:
        key = (line.category, line.rate)
        if key in merged:
            old = merged[key]
            merged[key] = TaxLine(line.category, line.rate, old.taxable_amount + line.taxable_amount, old.tax + line.tax)
        else:
            merged[key] = line
    return tuple(merged.values())


def net_from_gross(gross: Decimal, rate: Decimal) -> Decimal:
    """Return the amount without tax, for a gross amount that includes tax at a rate.

    The result is rounded to cents. A gross price of 119.00 at 19% has a net of 100.00.
    """
    return round_to_cents(gross / (1 + rate))


def tax_from_gross(gross: Decimal, rate: Decimal) -> Decimal:
    """Return the tax inside a gross amount: the gross amount less its net."""
    return gross - net_from_gross(gross, rate)
