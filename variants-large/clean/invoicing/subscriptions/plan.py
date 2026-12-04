"""Plans: what a subscription sells and how often it bills."""

import dataclasses
from collections.abc import Iterable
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
    def is_free(self) -> bool:
        """True when the plan costs nothing per period and has no setup fee."""
        return self.price == 0 and self.setup_fee == 0

    @property
    def annual_price(self) -> Decimal:
        """What a year of the plan costs, before tax and without the setup fee."""
        return self.price * (12 // self.period.months)

    def with_price(self, price: Decimal) -> "Plan":
        """Return a copy of the plan with another period price."""
        return dataclasses.replace(self, price=price)

    def with_trial(self, trial_days: int) -> "Plan":
        """Return a copy of the plan with another trial length."""
        return dataclasses.replace(self, trial_days=trial_days)

    def describe(self) -> str:
        """Return the plan in one line: "PRO Pro, 31.00 per month, 14 days trial"."""
        unit = "month" if self.period is BillingPeriod.MONTHLY else "year"
        parts = [f"{self.code} {self.name}, {self.price} per {unit}"]
        if self.trial_days:
            parts.append(f"{self.trial_days} days trial")
        if self.setup_fee:
            parts.append(f"setup fee {self.setup_fee}")
        if self.extra_seat_price:
            parts.append(f"{self.included_seats} seats included, {self.extra_seat_price} per extra seat")
        return ", ".join(parts)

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


class PlanCatalog:
    """The plans a business sells, by plan code, in the order they were added."""

    def __init__(self, plans: Iterable[Plan] = ()) -> None:
        self._plans: dict[str, Plan] = {}
        for plan in plans:
            self.add(plan)

    def add(self, plan: Plan) -> None:
        """Add a plan. Raise SubscriptionError if the code is taken."""
        if plan.code in self._plans:
            raise SubscriptionError(f"catalog already has a plan with code {plan.code}")
        self._plans[plan.code] = plan

    def get(self, code: str) -> Plan:
        """Return the plan with this code, ignoring case. Raise SubscriptionError if there is none."""
        try:
            return self._plans[code.strip().upper()]
        except KeyError:
            raise SubscriptionError(f"no plan with code {code.strip().upper()}") from None

    @property
    def plans(self) -> tuple[Plan, ...]:
        return tuple(self._plans.values())

    def for_period(self, period: BillingPeriod) -> tuple[Plan, ...]:
        """Return the plans that bill in a period, cheapest first. Plans of the same price keep catalog order."""
        return tuple(sorted((plan for plan in self._plans.values() if plan.period is period), key=lambda plan: plan.price))

    def cheapest_for(self, seats: int, period: BillingPeriod = BillingPeriod.MONTHLY) -> Plan | None:
        """Return the plan with the lowest price for a number of seats in a period, or None when no plan bills in that period.

        The price counts the extra seats of each plan.
        """
        candidates = self.for_period(period)
        if not candidates:
            return None
        return min(candidates, key=lambda plan: plan.price_for(seats))

    def recommend(self, seats: int, budget: Decimal, period: BillingPeriod = BillingPeriod.MONTHLY) -> Plan | None:
        """Return the plan with the most included seats that fits a budget for a number of seats, or None.

        A plan fits when its price for the seats is within the budget. Among
        the plans that fit, the one that costs most wins, because it gives
        the most for the money. On a tie the plan with more included seats wins.
        """
        fitting = [plan for plan in self.for_period(period) if plan.price_for(seats) <= budget]
        if not fitting:
            return None
        return max(fitting, key=lambda plan: (plan.price_for(seats), plan.included_seats))

    def upgrades_from(self, plan: Plan) -> tuple[Plan, ...]:
        """Return the plans of the same billing period that cost more than a plan, cheapest first.

        A plan change keeps the billing period, so these are the plans the customer can move to.
        """
        return tuple(other for other in self.for_period(plan.period) if other.price > plan.price)

    def __contains__(self, code: object) -> bool:
        return isinstance(code, str) and code.strip().upper() in self._plans

    def __len__(self) -> int:
        return len(self._plans)
