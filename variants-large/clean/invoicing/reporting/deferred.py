"""Deferred revenue: money billed for days of a subscription that have not been served yet."""

from collections.abc import Iterable
from datetime import date
from decimal import Decimal

from invoicing.core.money import sum_amounts
from invoicing.subscriptions.proration import unused_amount
from invoicing.subscriptions.subscription import Subscription, SubscriptionStatus


def deferred_revenue(subscriptions: Iterable[Subscription], on: date) -> Decimal:
    """Return the revenue of the unused days of the current billing periods on a day.

    Periods are billed in advance, so the price of the current period of an
    active subscription is deferred until its days are used. Paused and
    cancelled subscriptions and subscriptions that start after the day defer
    nothing. The amount is before tax.
    """
    return sum_amounts(_deferred_amount(subscription, on) for subscription in subscriptions)


def _deferred_amount(subscription: Subscription, on: date) -> Decimal:
    if subscription.status is not SubscriptionStatus.ACTIVE or on < subscription.start_date:
        return Decimal("0.00")
    start, end = subscription.current_period(on)
    return unused_amount(subscription.plan.price, start, end, on)
