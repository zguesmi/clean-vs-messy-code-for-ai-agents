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
    index = period_index(anchor, period, on)
    return period_start(anchor, period, index), previous_day(period_start(anchor, period, index + 1))


def period_index(anchor: date, period: BillingPeriod, on: date) -> int:
    """Return how many whole billing periods lie between the anchor and a day.

    Period 0 is the one that starts on the anchor.

    Raise SubscriptionError if the day is before the anchor.
    """
    if on < anchor:
        raise SubscriptionError(f"{on} is before the subscription starts on {anchor}")
    months = (on.year - anchor.year) * 12 + (on.month - anchor.month)
    index = months // period.months
    while period_start(anchor, period, index) > on:
        index -= 1
    while period_start(anchor, period, index + 1) <= on:
        index += 1
    return index


def next_period_start(anchor: date, period: BillingPeriod, on: date) -> date:
    """Return the first day of the billing period after the one that contains a day."""
    return period_start(anchor, period, period_index(anchor, period, on) + 1)


def periods_between(anchor: date, period: BillingPeriod, first: date, last: date) -> tuple[tuple[date, date], ...]:
    """Return every billing period that starts from the day first to the day last, both included.

    A period that is already running on first is not included. Each period is a pair of its first and last day.
    """
    result = []
    index = period_index(anchor, period, first)
    if period_start(anchor, period, index) < first:
        index += 1
    while period_start(anchor, period, index) <= last:
        start = period_start(anchor, period, index)
        result.append((start, previous_day(period_start(anchor, period, index + 1))))
        index += 1
    return tuple(result)


def label(start: date, end: date) -> str:
    """Return a period as text for invoice lines: "2026-01-01 to 2026-01-31"."""
    return f"{start.isoformat()} to {end.isoformat()}"


def is_period_start(anchor: date, period: BillingPeriod, day: date) -> bool:
    """Return True if a billing period starts on a day. A day before the anchor never starts one."""
    return day >= anchor and period_start(anchor, period, period_index(anchor, period, day)) == day


def renewal_dates_in(anchor: date, period: BillingPeriod, first: date, last: date) -> tuple[date, ...]:
    """Return the days from first to last, both included, on which a billing period starts.

    The first period starts on the anchor. Days before it do not count.
    """
    return tuple(start for start, _ in periods_between(anchor, period, max(first, anchor), last))


def periods_per_year(period: BillingPeriod) -> int:
    """Return how many billing periods a year has: 12 for monthly and 1 for yearly."""
    return 12 // period.months


def anniversary(anchor: date, on: date) -> date:
    """Return the next anniversary of the anchor on or after a day.

    February 29 has an anniversary on February 28 in years without a 29th.
    """
    candidate = add_months(anchor, 12 * max(on.year - anchor.year, 0))
    return candidate if candidate >= on else add_months(anchor, 12 * (on.year - anchor.year + 1))


def periods_started(anchor: date, period: BillingPeriod, on: date) -> int:
    """Return how many billing periods have started from the anchor up to and including a day.

    Zero before the anchor. The period that starts on the anchor counts as the first.
    """
    return 0 if on < anchor else period_index(anchor, period, on) + 1


def next_period_starts(anchor: date, period: BillingPeriod, on: date, count: int) -> tuple[date, ...]:
    """Return the first days of the next count billing periods after the one that contains a day.

    Raise SubscriptionError if the day is before the anchor.
    """
    index = period_index(anchor, period, on)
    return tuple(period_start(anchor, period, index + step) for step in range(1, count + 1))


def periods_of_year(anchor: date, period: BillingPeriod, year: int) -> tuple[tuple[date, date], ...]:
    """Return the billing periods that start in a calendar year, each as a first and a last day.

    The periods before the anchor are not included.
    """
    return periods_between(anchor, period, max(date(year, 1, 1), anchor), date(year, 12, 31))
