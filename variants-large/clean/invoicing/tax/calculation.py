"""Tax lines: the split of the net over tax categories and the tax on each share.

This module holds the one tax rule of the library. Every document that
carries tax gets its tax lines from tax_lines, through calculate_totals.
"""

from collections.abc import Mapping
from dataclasses import dataclass
from decimal import Decimal

from invoicing.core.money import ZERO, round_to_cents, sum_amounts
from invoicing.tax.category import TaxCategory
from invoicing.tax.rates import TaxRates


@dataclass(frozen=True)
class TaxLine:
    """Tax charged on the goods of one tax category."""

    category: TaxCategory
    rate: Decimal
    taxable_amount: Decimal
    tax: Decimal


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
    cents with ties rounded away from zero.
    """
    lines = []
    for category, taxable_amount in split_net(category_subtotals, net).items():
        rate = rates.rate_for(category)
        if rate > 0:
            lines.append(TaxLine(category, rate, taxable_amount, round_to_cents(taxable_amount * rate)))
    return tuple(lines)


def effective_rate(tax: Decimal, net: Decimal) -> Decimal:
    """Return the tax as a fraction of the net. A net of zero gives zero.

    Documents with several tax categories use it to show the rate they pay on average.
    """
    if net <= 0:
        return ZERO
    return tax / net
