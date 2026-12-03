"""Tier discounts: the loyalty discount of each customer tier."""

from decimal import Decimal

from invoicing.core.money import ZERO, round_to_cents
from invoicing.customers.customer import Customer, CustomerTier

# Share of the subtotal that each tier takes off, as a fraction.
TIER_DISCOUNT_RATES = {
    CustomerTier.STANDARD: ZERO,
    CustomerTier.SILVER: Decimal("0.05"),
    CustomerTier.GOLD: Decimal("0.10"),
}


def tier_discount_rate(customer: Customer | None) -> Decimal:
    """Return the loyalty discount rate of a customer. No customer gets the standard rate."""
    tier = customer.tier if customer else CustomerTier.STANDARD
    return TIER_DISCOUNT_RATES[tier]


def tier_discount(subtotal: Decimal, customer: Customer | None) -> Decimal:
    """Return the loyalty discount on a subtotal, rounded to cents."""
    return round_to_cents(subtotal * tier_discount_rate(customer))
