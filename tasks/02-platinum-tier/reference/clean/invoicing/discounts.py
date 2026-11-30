"""Discounts: the loyalty discount of each customer tier, and coupons."""

from dataclasses import dataclass
from datetime import date
from decimal import Decimal

from invoicing.customer import Customer, CustomerTier
from invoicing.money import ZERO, round_to_cents, to_decimal

# Share of the subtotal that each tier takes off, as a fraction.
TIER_DISCOUNT_RATES = {
    CustomerTier.STANDARD: ZERO,
    CustomerTier.SILVER: Decimal("0.05"),
    CustomerTier.GOLD: Decimal("0.10"),
    CustomerTier.PLATINUM: Decimal("0.15"),
}

HUNDRED = Decimal("100")


def tier_discount_rate(customer: Customer | None) -> Decimal:
    """Return the loyalty discount rate of a customer. No customer gets the standard rate."""
    tier = customer.tier if customer else CustomerTier.STANDARD
    return TIER_DISCOUNT_RATES[tier]


def tier_discount(subtotal: Decimal, customer: Customer | None) -> Decimal:
    """Return the loyalty discount on a subtotal, rounded to cents."""
    return round_to_cents(subtotal * tier_discount_rate(customer))


@dataclass(frozen=True)
class Coupon:
    """A promotion code that takes money off an invoice.

    A coupon takes off either a percentage, percent_off, or a fixed amount,
    amount_off. percent_off is above 0 and at most 100. It gives nothing when the amount it applies to is below
    minimum_subtotal. It is valid up to and including expires_on, if set.
    """

    code: str
    percent_off: Decimal | None = None
    amount_off: Decimal | None = None
    minimum_subtotal: Decimal = ZERO
    expires_on: date | None = None

    def __post_init__(self) -> None:
        code = self.code.strip().upper()
        if not code:
            raise ValueError("code must not be empty")
        if (self.percent_off is None) == (self.amount_off is None):
            raise ValueError("a coupon needs exactly one of percent_off and amount_off")
        if self.percent_off is not None:
            percent_off = to_decimal(self.percent_off, "percent_off")
            if not ZERO < percent_off <= HUNDRED:
                raise ValueError("percent_off must be above 0 and at most 100")
            object.__setattr__(self, "percent_off", percent_off)
        if self.amount_off is not None:
            amount_off = to_decimal(self.amount_off, "amount_off")
            if amount_off <= 0:
                raise ValueError("amount_off must be positive")
            object.__setattr__(self, "amount_off", amount_off)
        minimum_subtotal = to_decimal(self.minimum_subtotal, "minimum_subtotal")
        if minimum_subtotal < 0:
            raise ValueError("minimum_subtotal must not be negative")
        object.__setattr__(self, "code", code)
        object.__setattr__(self, "minimum_subtotal", minimum_subtotal)

    def is_expired_on(self, day: date) -> bool:
        return self.expires_on is not None and day > self.expires_on

    def discount_for(self, amount: Decimal) -> Decimal:
        """Return how much the coupon takes off amount, rounded to cents.

        The discount is never more than amount itself.
        """
        if amount < self.minimum_subtotal:
            return ZERO
        if self.percent_off is not None:
            return round_to_cents(amount * self.percent_off / HUNDRED)
        return round_to_cents(min(self.amount_off, amount))
