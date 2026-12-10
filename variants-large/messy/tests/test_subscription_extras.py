from datetime import date
from decimal import Decimal

import pytest

from conftest import make_customer
from invoicing import BillingPeriod, Plan, Subscription, SubscriptionError

START = date(2026, 1, 31)
PRO = Plan("PRO", "Pro", Decimal("31.00"))


def _sub(start=START, plan=PRO):
    return Subscription(make_customer(tax_exempt=True), plan, start)


def test_quotes_match_what_the_changes_do_and_change_nothing():
    first = _sub(date(2026, 1, 1))
    on = date(2026, 1, 11)

    cancel_quote = first.quote_cancellation(on)
    pause_quote = first.quote_pause(on)

    # Pro costs 31.00 for the 31 days of January, 1.00 a day.
    assert (cancel_quote.action, cancel_quote.period_days) == ("cancel", 31)
    assert cancel_quote.amount == Decimal(cancel_quote.unused_days)
    assert pause_quote.amount == cancel_quote.amount and pause_quote.action == "pause"
    assert first.status.value == "active"
    assert first.pause(on).totals.subtotal == pause_quote.amount


def test_plan_change_quote_is_the_net_of_the_change():
    subscription = _sub(date(2026, 1, 1))
    bigger = Plan("BIG", "Big", Decimal("62.00"))

    quote = subscription.quote_plan_change(bigger, date(2026, 1, 11))

    # Big costs twice as much as Pro, so the net is the credit for the unused days of Pro.
    assert (quote.action, quote.amount) == ("change plan", subscription.quote_cancellation(date(2026, 1, 11)).amount)
    assert subscription.plan is PRO
    assert subscription.change_plan(bigger, date(2026, 1, 11)).net == quote.amount


def test_quotes_refuse_what_the_change_refuses():
    subscription = _sub(date(2026, 1, 1))
    subscription.cancel(date(2026, 1, 5))

    with pytest.raises(SubscriptionError):
        subscription.quote_cancellation(date(2026, 1, 6))
    with pytest.raises(SubscriptionError):
        subscription.quote_plan_change(Plan("BIG", "Big", Decimal("62.00")), date(2026, 1, 6))


def test_periods_billed_counts_started_periods():
    subscription = _sub(date(2026, 1, 1))

    assert subscription.periods_billed_since_start(date(2025, 12, 31)) == 0
    assert subscription.periods_billed_since_start(date(2026, 1, 1)) == 1
    assert subscription.periods_billed_since_start(date(2026, 3, 15)) == 3


def test_renewals_of_a_month_end_start_follow_the_anchor():
    subscription = _sub()

    assert subscription.next_renewal_date(date(2026, 2, 10)) == date(2026, 2, 28)
    assert subscription.next_renewal_date(date(2026, 2, 28)) == date(2026, 3, 31)


def test_renewal_days_and_dates():
    subscription = _sub(date(2026, 1, 15))

    assert subscription.is_renewal_day(date(2026, 3, 15))
    assert subscription.is_renewal_day(date(2026, 1, 15))
    assert not subscription.is_renewal_day(date(2026, 3, 16))
    assert not subscription.is_renewal_day(date(2026, 1, 14))
    assert subscription.renewal_dates(date(2026, 1, 1), date(2026, 4, 30)) == (date(2026, 1, 15), date(2026, 2, 15), date(2026, 3, 15), date(2026, 4, 15))
    assert subscription.renewal_dates(date(2026, 1, 16), date(2026, 2, 14)) == ()


def test_periods_per_year_and_anniversary():
    yearly = Plan("YR", "Yearly", Decimal("365.00"), BillingPeriod.YEARLY)

    assert _sub().periods_per_year == 12
    assert _sub(plan=yearly).periods_per_year == 1
    assert _sub(date(2024, 2, 29)).next_anniversary(date(2026, 1, 1)) == date(2026, 2, 28)
    assert _sub(date(2024, 2, 29)).next_anniversary(date(2028, 2, 29)) == date(2028, 2, 29)
    assert _sub(date(2026, 5, 10)).next_anniversary(date(2026, 5, 11)) == date(2027, 5, 10)
