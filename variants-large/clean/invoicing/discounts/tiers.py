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


# Spend over the last twelve months that earns each tier, highest tier first.
TIER_SPEND_THRESHOLDS = (
    (CustomerTier.GOLD, Decimal("20000.00")),
    (CustomerTier.SILVER, Decimal("5000.00")),
)


def tier_for_spend(spend: Decimal) -> CustomerTier:
    """Return the highest tier that a spend over twelve months earns.

    A spend exactly at a threshold earns the tier.
    """
    for tier, threshold in TIER_SPEND_THRESHOLDS:
        if spend >= threshold:
            return tier
    return CustomerTier.STANDARD


def spend_to_next_tier(spend: Decimal) -> Decimal | None:
    """Return how much more must be spent to reach the next tier, or None when the top tier is reached."""
    missing = [threshold - spend for _, threshold in TIER_SPEND_THRESHOLDS if threshold > spend]
    return min(missing) if missing else None


def tier_benefits(tier: CustomerTier) -> str:
    """Return what a tier gets in one sentence: the discount, the payment terms and the credit limit."""
    from invoicing.customers.credit_limit import TIER_CREDIT_LIMITS
    from invoicing.invoices.payment_terms import PAYMENT_TERMS_DAYS

    return (
        f"{(TIER_DISCOUNT_RATES[tier] * 100).normalize():f}% discount, "
        f"{PAYMENT_TERMS_DAYS[tier]} days to pay, credit limit {TIER_CREDIT_LIMITS[tier]}"
    )


def tier_ladder() -> tuple[tuple[CustomerTier, Decimal], ...]:
    """Return the tiers from the lowest to the highest, each with the spend over twelve months that earns it."""
    thresholds = dict(TIER_SPEND_THRESHOLDS)
    return tuple((tier, thresholds.get(tier, ZERO)) for tier in CustomerTier)
