"""Plans: what a subscription sells and how often it bills."""

from dataclasses import dataclass
from decimal import Decimal
from enum import Enum

from invoicing.core.errors import SubscriptionError
from invoicing.core.money import ZERO, round_to_cents, to_non_negative
from invoicing.tax.category import TaxCategory


class BillingPeriod(Enum):
    """How often a plan bills. The value of each member is its length in months."""

    MONTHLY = 1
    YEARLY = 12

    @property
    def months(self) -> int:
        return self.value


@dataclass(frozen=True)
class Plan:
    """A plan a customer can subscribe to.

    price is the price of one billing period, before tax. It covers
    included_seats users. Each further seat costs extra_seat_price per
    period. The first trial_days days after the start are free. setup_fee is
    charged once, on the first invoice after the trial.
    """

    code: str
    name: str
    price: Decimal
    period: BillingPeriod = BillingPeriod.MONTHLY
    tax_category: TaxCategory = TaxCategory.STANDARD
    trial_days: int = 0
    setup_fee: Decimal = ZERO
    included_seats: int = 1
    extra_seat_price: Decimal = ZERO

    def __post_init__(self) -> None:
        code = self.code.strip().upper()
        name = self.name.strip()
        if not code:
            raise ValueError("code must not be empty")
        if not name:
            raise ValueError("name must not be empty")
        if isinstance(self.trial_days, bool) or not isinstance(self.trial_days, int) or self.trial_days < 0:
            raise ValueError("trial_days must be a whole number of 0 or more")
        if isinstance(self.included_seats, bool) or not isinstance(self.included_seats, int) or self.included_seats < 1:
            raise ValueError("included_seats must be a whole number of 1 or more")
        object.__setattr__(self, "code", code)
        object.__setattr__(self, "name", name)
        object.__setattr__(self, "price", to_non_negative(self.price, "price"))
        object.__setattr__(self, "setup_fee", to_non_negative(self.setup_fee, "setup_fee"))
        object.__setattr__(self, "extra_seat_price", to_non_negative(self.extra_seat_price, "extra_seat_price"))

    def price_for(self, seats: int) -> Decimal:
        """Return the price of one billing period for a number of seats, before tax."""
        if seats < 1:
            raise SubscriptionError("a subscription needs at least one seat")
        return self.price + max(seats - self.included_seats, 0) * self.extra_seat_price

    @property
    def monthly_price(self) -> Decimal:
        """The price of one month: the period price divided by the months of the period, rounded to cents."""
        return round_to_cents(self.price / self.period.months)

    def saving_against(self, monthly_plan: "Plan") -> Decimal:
        """Return how much a year costs less on this plan than on a monthly plan.

        The result is zero when this plan is not cheaper over a year.
        """
        own_year = self.price * (12 // self.period.months)
        other_year = monthly_plan.price * (12 // monthly_plan.period.months)
        return max(other_year - own_year, ZERO)


@dataclass(frozen=True)
class AddOn:
    """An extra a subscription pays for in every billing period, such as priority support."""

    code: str
    name: str
    price: Decimal
    tax_category: TaxCategory = TaxCategory.STANDARD

    def __post_init__(self) -> None:
        code = self.code.strip().upper()
        name = self.name.strip()
        if not code:
            raise ValueError("code must not be empty")
        if not name:
            raise ValueError("name must not be empty")
        object.__setattr__(self, "code", code)
        object.__setattr__(self, "name", name)
        object.__setattr__(self, "price", to_non_negative(self.price, "price"))
