"""Tier discounts: the loyalty discount of each customer tier."""

from dataclasses import dataclass
from datetime import date, timedelta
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


@dataclass(frozen=True)
class LoyaltyPolicy:
    """How loyalty points are earned, spent and lost.

    Customers earn points_per_currency_unit points for every whole currency
    unit of net revenue. A point is worth point_value when spent. Points
    expire expiry_days days after the day they were earned.
    """

    points_per_currency_unit: Decimal = Decimal("1")
    point_value: Decimal = Decimal("0.01")
    expiry_days: int = 365

    def __post_init__(self) -> None:
        for field in ("points_per_currency_unit", "point_value"):
            if getattr(self, field) <= 0:
                raise ValueError(f"{field} must be positive")
        if self.expiry_days < 1:
            raise ValueError("expiry_days must be at least 1")

    def points_for(self, net_revenue: Decimal) -> int:
        """Return the points a net revenue earns: whole currency units times the rate, rounded down."""
        return int(net_revenue.to_integral_value(rounding="ROUND_DOWN") * self.points_per_currency_unit)


@dataclass(frozen=True)
class PointsEntry:
    """Points earned or spent by one customer on one day. Spent points are negative."""

    customer_id: str
    points: int
    on: date
    reason: str


class LoyaltyBook:
    """The loyalty points of all customers.

    Points earned expire after the days of the policy, oldest first. A
    customer spends the oldest points first, so a spend never wastes points
    that are about to expire while newer ones are kept.
    """

    def __init__(self, policy: LoyaltyPolicy | None = None) -> None:
        self._policy = policy or LoyaltyPolicy()
        self._entries: list[PointsEntry] = []

    @property
    def policy(self) -> LoyaltyPolicy:
        return self._policy

    def earn(self, customer_id: str, net_revenue: Decimal, on: date, reason: str = "purchase") -> int:
        """Give a customer the points a net revenue earns, and return the points. Revenue of zero or less earns none."""
        points = self._policy.points_for(max(net_revenue, ZERO))
        if points:
            self._entries.append(PointsEntry(customer_id, points, on, reason))
        return points

    def balance(self, customer_id: str, on: date) -> int:
        """Return the points a customer can spend on a day: earned, not yet expired, less what was spent."""
        return sum(remaining for remaining, _ in self._open_lots(customer_id, on))

    def expiring(self, customer_id: str, on: date, within_days: int = 30) -> int:
        """Return how many points of a customer expire in the next days, counting from the day."""
        limit = on + timedelta(days=within_days)
        return sum(
            remaining
            for remaining, earned_on in self._open_lots(customer_id, on)
            if earned_on + timedelta(days=self._policy.expiry_days) <= limit
        )

    def spend(self, customer_id: str, points: int, on: date) -> Decimal:
        """Spend points of a customer and return what they are worth, rounded to cents.

        Raises:
            ValueError: If points is not positive or more than the customer can spend on the day.
        """
        if points <= 0:
            raise ValueError("points must be positive")
        available = self.balance(customer_id, on)
        if points > available:
            raise ValueError(f"customer {customer_id} has {available} points, cannot spend {points}")
        self._entries.append(PointsEntry(customer_id, -points, on, "spent"))
        return round_to_cents(points * self._policy.point_value)

    def history(self, customer_id: str) -> tuple[PointsEntry, ...]:
        """Return the entries of a customer in the order they were made."""
        return tuple(entry for entry in self._entries if entry.customer_id == customer_id)

    def _open_lots(self, customer_id: str, on: date) -> list[tuple[int, date]]:
        """Return the earned lots that can still be spent on a day as pairs of points left and earning day, oldest first."""
        earned = sorted(
            ((entry.points, entry.on) for entry in self._entries if entry.customer_id == customer_id and entry.points > 0 and entry.on <= on),
            key=lambda lot: lot[1],
        )
        spent = sum(-entry.points for entry in self._entries if entry.customer_id == customer_id and entry.points < 0 and entry.on <= on)
        lots = []
        for points, earned_on in earned:
            used = min(points, spent)
            spent -= used
            left = points - used
            if left and earned_on + timedelta(days=self._policy.expiry_days) > on:
                lots.append((left, earned_on))
        return lots
