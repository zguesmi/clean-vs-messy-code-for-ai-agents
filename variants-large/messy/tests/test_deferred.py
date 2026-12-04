from datetime import date
from decimal import Decimal

import pytest

from conftest import make_customer
from invoicing import BillingPeriod, Plan, Subscription, deferred_revenue

PLAN = Plan("PRO", "Pro", Decimal("31.00"))
START = date(2026, 1, 1)


def _subscription(plan=PLAN, start=START, customer_id="C-1"):
    return Subscription(make_customer(customer_id), plan, start)


def test_no_subscriptions_defer_nothing():
    assert deferred_revenue([], date(2026, 1, 10)) == Decimal("0.00")


def test_on_the_first_day_of_a_period_the_whole_price_is_deferred():
    assert deferred_revenue([_subscription()], START) == Decimal("31.00")


def test_mid_period_defers_the_unused_days():
    # January has 31 days. On January 11 ten days are used, 21 are unused.
    assert deferred_revenue([_subscription()], date(2026, 1, 11)) == Decimal("21.00")


def test_last_day_of_a_period_defers_one_day():
    assert deferred_revenue([_subscription()], date(2026, 1, 31)) == Decimal("1.00")


def test_next_period_starts_a_new_deferral():
    # February has 28 days. On February 15 fourteen days are used and fourteen are unused.
    assert deferred_revenue([_subscription()], date(2026, 2, 15)) == Decimal("15.50")


def test_deferred_amounts_of_subscriptions_add_up():
    other = Plan("BASIC", "Basic", Decimal("62.00"))
    subscriptions = [_subscription(), _subscription(other, customer_id="C-2")]

    assert deferred_revenue(subscriptions, date(2026, 1, 11)) == Decimal("63.00")


def test_yearly_plan_defers_over_the_year():
    yearly = Plan("YR", "Yearly", Decimal("365.00"), BillingPeriod.YEARLY)

    assert deferred_revenue([_subscription(yearly)], date(2026, 4, 11)) == Decimal("365.00") - Decimal("100.00")


def test_amount_is_rounded_to_cents():
    plan = Plan("ODD", "Odd", Decimal("10.00"))

    assert deferred_revenue([_subscription(plan)], date(2026, 1, 2)) == Decimal("9.68")


def test_cancelled_subscription_defers_nothing():
    subscription = _subscription()
    subscription.cancel(date(2026, 1, 10))

    assert deferred_revenue([subscription], date(2026, 1, 12)) == Decimal("0.00")


def test_paused_subscription_defers_nothing():
    subscription = _subscription()
    subscription.pause(date(2026, 1, 10))

    assert deferred_revenue([subscription], date(2026, 1, 12)) == Decimal("0.00")


def test_subscription_that_starts_later_defers_nothing():
    assert deferred_revenue([_subscription(start=date(2026, 3, 1))], date(2026, 1, 12)) == Decimal("0.00")


def test_a_day_before_the_start_is_not_an_error():
    assert deferred_revenue([_subscription()], date(2025, 12, 1)) == Decimal("0.00")
