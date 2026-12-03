"""Billing periods: the start and end date of each period of a subscription."""

from datetime import date

from invoicing.core.dates import add_months, previous_day
from invoicing.core.errors import SubscriptionError
from invoicing.subscriptions.plan import BillingPeriod


def period_start(anchor: date, period: BillingPeriod, index: int) -> date:
    """Return the first day of the billing period with this index.

    Period 0 starts on the anchor. Every start is counted from the anchor, not
    from the previous start, so a subscription that starts on January 31
    bills again on February 28 and then on March 31.
    """
    return add_months(anchor, index * period.months)


def current_period(anchor: date, period: BillingPeriod, on: date) -> tuple[date, date]:
    """Return the first and the last day of the billing period that contains a day.

    Raise SubscriptionError if the day is before the anchor.
    """
    if on < anchor:
        raise SubscriptionError(f"{on} is before the subscription starts on {anchor}")
    index = _period_index(anchor, period, on)
    return period_start(anchor, period, index), previous_day(period_start(anchor, period, index + 1))


def _period_index(anchor: date, period: BillingPeriod, on: date) -> int:
    """Return how many whole billing periods lie between the anchor and a day."""
    months = (on.year - anchor.year) * 12 + (on.month - anchor.month)
    index = months // period.months
    while period_start(anchor, period, index) > on:
        index -= 1
    while period_start(anchor, period, index + 1) <= on:
        index += 1
    return index
