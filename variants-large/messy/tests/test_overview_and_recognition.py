from datetime import date
from decimal import Decimal

import pytest

from conftest import make_customer
from invoicing import (
    AddOn,
    BillingPeriod,
    PriceList,
    Plan,
    Product,
    Subscription,
    SubscriptionError,
    SubscriptionStatus,
    recognition_schedule,
    render_recognition_schedule,
    render_subscription,
)

CUSTOMER = make_customer(tax_exempt=True)


def test_below_cost_lists_the_products_sold_at_a_loss():
    cheap = Product("A-1", "A", Decimal("10.00"), cost_price=Decimal("6.00"))
    fine = Product("B-1", "B", Decimal("10.00"), cost_price=Decimal("4.00"))
    unknown = Product("C-1", "C", Decimal("10.00"))
    prices = PriceList({"A-1": Decimal("5.00"), "B-1": Decimal("5.00"), "C-1": Decimal("0.01")}, breaks={"B-1": [(10, Decimal("3.00"))]})

    assert prices.below_cost([cheap, fine, unknown]) == (cheap,)
    assert prices.below_cost([cheap, fine, unknown], quantity=10) == (cheap, fine)


def _subscription(plan=None, **options):
    return Subscription(CUSTOMER, plan or Plan("PRO", "Pro", Decimal("30.00")), date(2026, 1, 1), **options)


def test_overview_has_the_state_of_the_day():
    subscription = _subscription(Plan("PRO", "Pro", Decimal("30.00"), trial_days=14), seats=1)
    subscription.add_add_on(AddOn("SUP", "Support", Decimal("10.00")))
    subscription.renew(date(2026, 1, 1))
    subscription.schedule_cancellation(date(2026, 1, 20))

    overview = subscription.summary(date(2026, 1, 10))

    assert (overview.reference, overview.status, overview.plan_code, overview.seats) == ("SUB-C-1-20260101", SubscriptionStatus.ACTIVE, "PRO", 1)
    assert overview.add_on_codes == ("SUP",)
    assert (overview.period_start, overview.period_end, overview.next_renewal) == (date(2026, 1, 1), date(2026, 1, 31), date(2026, 2, 1))
    assert (overview.renewals, overview.in_trial, overview.period_price, overview.scheduled_end) == (1, True, Decimal("40.00"), date(2026, 1, 31))


def test_overview_before_the_start_is_an_error():
    with pytest.raises(SubscriptionError):
        _subscription().summary(date(2025, 12, 1))


def test_subscription_text():
    subscription = _subscription()
    subscription.schedule_cancellation(date(2026, 1, 5))

    text = render_subscription(subscription.summary(date(2026, 1, 10)))

    assert text.splitlines()[0] == "Subscription SUB-C-1-20260101"
    assert "Plan:            PRO" in text and "Add-ons:         none" in text
    assert text.splitlines()[-1] == "Ends on:         2026-01-31"
    assert "Trial" not in text


def test_a_yearly_price_is_recognized_in_twelve_monthly_parts():
    yearly = Plan("YR", "Yearly", Decimal("100.00"), BillingPeriod.YEARLY)

    schedule = recognition_schedule(_subscription(yearly), date(2026, 5, 5))

    assert len(schedule) == 12
    assert schedule[0] == ("2026-01", Decimal("8.34")) and schedule[-1] == ("2026-12", Decimal("8.33"))
    assert sum(amount for _, amount in schedule) == Decimal("100.00")


def test_a_monthly_price_is_recognized_in_one_part_and_a_trial_has_nothing_to_recognize():
    assert recognition_schedule(_subscription(), date(2026, 3, 5)) == (("2026-03", Decimal("30.00")),)
    trial = _subscription(Plan("PRO", "Pro", Decimal("30.00"), trial_days=14))
    assert recognition_schedule(trial, date(2026, 1, 5)) == (("2026-01", Decimal("0.00")),)


def test_paused_and_cancelled_subscriptions_have_no_schedule():
    subscription = _subscription()
    subscription.cancel(date(2026, 1, 10))

    assert recognition_schedule(subscription, date(2026, 1, 11)) == ()
    assert render_recognition_schedule(()) == "Nothing to recognize"


def test_recognition_text_has_a_total_row():
    text = render_recognition_schedule(recognition_schedule(_subscription(Plan("YR", "Yearly", Decimal("120.00"), BillingPeriod.YEARLY)), date(2026, 2, 1)))

    assert text.splitlines()[-1].split() == ["Total", "120.00"]
    assert len(text.splitlines()) == 15
