"""Tier discounts: the loyalty discount of each customer tier."""

from dataclasses import dataclass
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


@dataclass(frozen=True)
class TierProgress:
    """How far a customer is from the next tier.

    spend is the spend over twelve months. next_tier is None at the top.
    missing is what is left to spend for the next tier. progress is the
    spend as a fraction of the threshold of the next tier, to four decimals, at most one.
    """

    earned_tier: CustomerTier
    next_tier: CustomerTier | None
    spend: Decimal
    missing: Decimal | None
    progress: Decimal


def tier_progress(spend: Decimal) -> TierProgress:
    """Return the tier a spend has earned and how far it is from the next one."""
    earned = tier_for_spend(spend)
    thresholds = tier_ladder()
    position = [tier for tier, _ in thresholds].index(earned)
    if position + 1 >= len(thresholds):
        return TierProgress(earned, None, spend, None, Decimal("1.0000"))
    next_tier, threshold = thresholds[position + 1]
    fraction = min(spend / threshold, Decimal("1")).quantize(Decimal("0.0001"))
    return TierProgress(earned, next_tier, spend, threshold - spend, fraction)
