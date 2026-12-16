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


def _cancellation_credit(subscription, on):
    return subscription.quote_cancellation(on).amount


def test_on_the_first_day_of_a_period_the_deferral_is_the_cancellation_credit():
    subscription = _subscription()

    assert deferred_revenue([subscription], START) == _cancellation_credit(subscription, START)
    assert Decimal("0.00") < deferred_revenue([subscription], START) <= Decimal("31.00")


def test_mid_period_defers_the_unused_days():
    # January has 31 days and the plan costs 31.00, so every unused day defers 1.00.
    subscription = _subscription()
    on = date(2026, 1, 11)

    assert deferred_revenue([subscription], on) == Decimal(subscription.quote_cancellation(on).unused_days)


def test_the_deferral_shrinks_until_the_last_day_of_a_period():
    subscription = _subscription()
    amounts = [deferred_revenue([subscription], date(2026, 1, day)) for day in (1, 11, 31)]

    assert amounts[0] > amounts[1] > amounts[2] >= Decimal("0.00")
    assert amounts[2] == _cancellation_credit(subscription, date(2026, 1, 31))


def test_next_period_starts_a_new_deferral():
    # February has 28 days, so every unused day defers 31.00 / 28.
    subscription = _subscription()
    on = date(2026, 2, 15)

    assert deferred_revenue([subscription], on) == _cancellation_credit(subscription, on)
    assert deferred_revenue([subscription], on) > deferred_revenue([subscription], date(2026, 1, 31))


def test_deferred_amounts_of_subscriptions_add_up():
    other = Plan("BASIC", "Basic", Decimal("62.00"))
    first, second = _subscription(), _subscription(other, customer_id="C-2")
    on = date(2026, 1, 11)

    assert deferred_revenue([first, second], on) == deferred_revenue([first], on) + deferred_revenue([second], on)
    assert deferred_revenue([second], on) == 2 * deferred_revenue([first], on)


def test_yearly_plan_defers_over_the_year():
    # 2026 has 365 days and the plan costs 365.00, so every unused day defers 1.00.
    yearly = _subscription(Plan("YR", "Yearly", Decimal("365.00"), BillingPeriod.YEARLY))
    on = date(2026, 4, 11)

    assert deferred_revenue([yearly], on) == Decimal(yearly.quote_cancellation(on).unused_days)


def test_amount_is_rounded_to_cents():
    subscription = _subscription(Plan("ODD", "Odd", Decimal("10.00")))
    amount = deferred_revenue([subscription], date(2026, 1, 2))

    assert amount == amount.quantize(Decimal("0.01"))
    assert amount == _cancellation_credit(subscription, date(2026, 1, 2))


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
