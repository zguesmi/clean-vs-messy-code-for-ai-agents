"""Subscription reports: deferred and earned revenue, recurring revenue and churn."""

from collections.abc import Iterable
from dataclasses import dataclass
from datetime import date
from decimal import Decimal

from invoicing.core.dates import ReportPeriod
from invoicing.core.money import ZERO, round_to_cents, sum_amounts
from invoicing.subscriptions.proration import unused_amount, used_amount
from invoicing.subscriptions.subscription import Subscription, SubscriptionStatus


@dataclass(frozen=True)
class PlanRecurringRevenue:
    """Recurring revenue of the active subscriptions on one plan."""

    plan_code: str
    subscriptions: int
    monthly: Decimal


@dataclass(frozen=True)
class SubscriptionSummary:
    """The subscriptions of a business on one day.

    monthly_recurring_revenue is what active subscriptions bill per month,
    before tax, with a yearly plan counted as a twelfth. plans lists the
    plans with active subscriptions, sorted by plan code.
    """

    on: date
    active: int
    paused: int
    cancelled: int
    monthly_recurring_revenue: Decimal
    plans: tuple[PlanRecurringRevenue, ...]

    @property
    def annual_recurring_revenue(self) -> Decimal:
        """Twelve months of monthly recurring revenue."""
        return self.monthly_recurring_revenue * 12


def deferred_revenue(subscriptions: Iterable[Subscription], on: date) -> Decimal:
    """Return the revenue of the unused days of the current billing periods on a day.

    Periods are billed in advance, so the price of the current period of an
    active subscription is deferred until its days are used. Paused and
    cancelled subscriptions and subscriptions that start after the day defer
    nothing. The amount is before tax.
    """
    return sum_amounts(_deferred_amount(subscription, on) for subscription in subscriptions)


def earned_revenue(subscriptions: Iterable[Subscription], on: date) -> Decimal:
    """Return the revenue of the used days of the current billing periods on a day.

    It is the other part of the period price: earned plus deferred is the
    price of the periods that are billed in advance.
    """
    return sum_amounts(_earned_amount(subscription, on) for subscription in subscriptions)


def monthly_recurring_revenue(subscriptions: Iterable[Subscription], on: date) -> Decimal:
    """Return what active subscriptions bill per month on a day, before tax.

    A subscription counts from its start date. A yearly period price counts
    as a twelfth. Seats and add-ons are part of the price.
    """
    return sum_amounts(_monthly_amount(subscription) for subscription in subscriptions if _is_recurring(subscription, on))


def subscription_summary(subscriptions: Iterable[Subscription], on: date) -> SubscriptionSummary:
    """Return the status counts and the recurring revenue of subscriptions on a day.

    Subscriptions that start after the day are not counted.
    """
    started = [subscription for subscription in subscriptions if subscription.start_date <= on]
    recurring = [subscription for subscription in started if _is_recurring(subscription, on)]
    plans = []
    for code in sorted({subscription.plan.code for subscription in recurring}):
        on_plan = [subscription for subscription in recurring if subscription.plan.code == code]
        plans.append(PlanRecurringRevenue(code, len(on_plan), sum_amounts(_monthly_amount(s) for s in on_plan)))
    return SubscriptionSummary(
        on,
        len(recurring),
        sum(1 for s in started if s.status is SubscriptionStatus.PAUSED),
        sum(1 for s in started if s.status is SubscriptionStatus.CANCELLED),
        sum_amounts(plan.monthly for plan in plans),
        tuple(plans),
    )


def churn_rate(subscriptions: Iterable[Subscription], start: date, end: date) -> Decimal | None:
    """Return the share of subscriptions that were cancelled in a period, as a fraction rounded to four decimals.

    The share is of the subscriptions that were running when the period
    started: begun before the first day and not ended before it. Returns None
    when none were running, because the share has no meaning then.
    """
    period = ReportPeriod(start, end)
    running = [
        subscription
        for subscription in subscriptions
        if subscription.start_date < period.start and (subscription.ended_on is None or subscription.ended_on >= period.start)
    ]
    if not running:
        return None
    lost = sum(1 for subscription in running if subscription.ended_on is not None and period.contains(subscription.ended_on))
    return (Decimal(lost) / len(running)).quantize(Decimal("0.0001"))


def _is_recurring(subscription: Subscription, on: date) -> bool:
    return subscription.status is SubscriptionStatus.ACTIVE and subscription.start_date <= on


def _monthly_amount(subscription: Subscription) -> Decimal:
    return round_to_cents(subscription.period_price / subscription.plan.period.months)


def _deferred_amount(subscription: Subscription, on: date) -> Decimal:
    if subscription.status is not SubscriptionStatus.ACTIVE or on < subscription.start_date:
        return ZERO
    start, end = subscription.current_period(on)
    return unused_amount(subscription.billed_price_with(subscription.plan, on), start, end, on)


def _earned_amount(subscription: Subscription, on: date) -> Decimal:
    if subscription.status is not SubscriptionStatus.ACTIVE or on < subscription.start_date:
        return ZERO
    start, end = subscription.current_period(on)
    return used_amount(subscription.billed_price_with(subscription.plan, on), start, end, on)
