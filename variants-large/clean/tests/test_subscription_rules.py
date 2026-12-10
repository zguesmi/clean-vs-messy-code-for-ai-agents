from datetime import date
from decimal import Decimal

import pytest

from conftest import make_customer
from invoicing import (
    AddOn,
    BillingPeriod,
    Coupon,
    CouponError,
    Plan,
    Subscription,
    SubscriptionError,
    SubscriptionStatus,
    TaxCategory,
)

START = date(2026, 1, 1)
CUSTOMER = make_customer(tax_exempt=True)
PRO = Plan("PRO", "Pro", Decimal("31.00"))
TEAM = Plan("TEAM", "Team", Decimal("40.00"), included_seats=3, extra_seat_price=Decimal("5.00"))
SUPPORT = AddOn("SUP", "Priority support", Decimal("10.00"))


def _sub(plan=PRO, **options):
    return Subscription(CUSTOMER, plan, START, **options)


def _lines(invoice):
    return [(line.description, line.unit_price) for line in invoice.line_items]


# Plans


def test_plan_price_covers_the_included_seats():
    assert TEAM.price_for(1) == Decimal("40.00")
    assert TEAM.price_for(3) == Decimal("40.00")


def test_each_extra_seat_adds_the_seat_price():
    assert TEAM.price_for(5) == Decimal("50.00")


def test_plan_needs_at_least_one_seat():
    with pytest.raises(SubscriptionError):
        TEAM.price_for(0)


@pytest.mark.parametrize("field, value", [("trial_days", -1), ("included_seats", 0), ("setup_fee", Decimal("-1")), ("extra_seat_price", Decimal("-1"))])
def test_bad_plan_numbers_are_rejected(field, value):
    with pytest.raises(ValueError):
        Plan("X", "X", Decimal("1"), **{field: value})


def test_monthly_price_of_a_yearly_plan_is_a_twelfth():
    assert Plan("Y", "Yearly", Decimal("100.00"), BillingPeriod.YEARLY).monthly_price == Decimal("8.33")
    assert PRO.monthly_price == Decimal("31.00")


def test_yearly_plan_saving_against_the_monthly_plan():
    yearly = Plan("Y", "Yearly", Decimal("300.00"), BillingPeriod.YEARLY)
    monthly = Plan("M", "Monthly", Decimal("31.00"))

    assert yearly.saving_against(monthly) == Decimal("72.00")
    assert monthly.saving_against(yearly) == Decimal("0.00")


def test_add_on_is_normalized_and_checked():
    assert AddOn(" sup ", " Support ", Decimal("5")).code == "SUP"
    with pytest.raises(ValueError):
        AddOn("", "Support", Decimal("5"))
    with pytest.raises(ValueError):
        AddOn("SUP", "Support", Decimal("-5"))


# Seats and add-ons


def test_seats_change_the_renewal_price():
    subscription = _sub(TEAM, seats=5)

    assert subscription.period_price == Decimal("50.00")
    assert subscription.renew(START).total == Decimal("50.00")


def test_a_subscription_needs_valid_seats():
    with pytest.raises(SubscriptionError):
        _sub(seats=0)


def test_change_seats_counts_from_the_next_renewal():
    subscription = _sub(TEAM, seats=3)
    first = subscription.renew(START)

    subscription.change_seats(6)
    second = subscription.renew(date(2026, 2, 1))

    assert (first.total, second.total) == (Decimal("40.00"), Decimal("55.00"))


def test_change_seats_needs_an_active_subscription():
    subscription = _sub(TEAM)
    subscription.cancel(START)

    with pytest.raises(SubscriptionError):
        subscription.change_seats(2)


def test_add_ons_become_lines_of_the_renewal():
    subscription = _sub()
    subscription.add_add_on(SUPPORT)

    invoice = subscription.renew(START)

    assert _lines(invoice) == [("Pro 2026-01-01 to 2026-01-31", Decimal("31.00")), ("Priority support 2026-01-01 to 2026-01-31", Decimal("10.00"))]
    assert subscription.period_price == Decimal("41.00")


def test_add_on_can_be_removed_again():
    subscription = _sub()
    subscription.add_add_on(SUPPORT)

    subscription.remove_add_on("sup")

    assert subscription.add_ons == ()


def test_add_on_errors():
    subscription = _sub()
    subscription.add_add_on(SUPPORT)

    with pytest.raises(SubscriptionError, match="already"):
        subscription.add_add_on(SUPPORT)
    with pytest.raises(SubscriptionError, match="no add-on"):
        subscription.remove_add_on("NOPE")


def test_add_ons_are_part_of_the_unused_days_credit():
    subscription = _sub()
    subscription.add_add_on(SUPPORT)

    without_add_on = _sub().cancel(date(2026, 1, 11))
    note = subscription.cancel(date(2026, 1, 11))

    # The plan costs 31.00 and the add-on 10.00, so the credit grows by 10/31.
    assert note.totals.subtotal == (without_add_on.totals.subtotal * Decimal("41") / Decimal("31")).quantize(Decimal("0.01"))


def test_add_on_keeps_its_own_tax_category():
    from invoicing import Invoice

    subscription = Subscription(make_customer(), PRO, START)
    subscription.add_add_on(AddOn("BK", "Handbook", Decimal("20.00"), TaxCategory.REDUCED))

    invoice = subscription.renew(START)

    assert {line.tax_category for line in invoice.line_items} == {TaxCategory.STANDARD, TaxCategory.REDUCED}
    assert invoice.tax == Decimal("5.89") + Decimal("1.40")


# Trial and setup fee


def test_trial_period_is_free():
    plan = Plan("PRO", "Pro", Decimal("31.00"), trial_days=14)
    subscription = _sub(plan)

    invoice = subscription.renew(date(2026, 1, 10))

    assert invoice.total == Decimal("0.00")
    assert "(trial)" in invoice.line_items[0].description


def test_trial_covers_the_days_before_its_end():
    subscription = _sub(Plan("PRO", "Pro", Decimal("31.00"), trial_days=14))

    assert subscription.trial_ends_on == date(2026, 1, 15)
    assert subscription.in_trial(date(2026, 1, 14))
    assert not subscription.in_trial(date(2026, 1, 15))
    assert not subscription.in_trial(date(2025, 12, 31))


def test_a_plan_without_a_trial_is_never_in_trial():
    assert not _sub().in_trial(START)


def test_cancelling_in_the_trial_credits_nothing():
    subscription = _sub(Plan("PRO", "Pro", Decimal("31.00"), trial_days=14))

    assert subscription.cancel(date(2026, 1, 5)).total == Decimal("0.00")


def test_add_ons_are_free_in_the_trial():
    subscription = _sub(Plan("PRO", "Pro", Decimal("31.00"), trial_days=14))
    subscription.add_add_on(SUPPORT)

    assert len(subscription.renew(START).line_items) == 1


def test_setup_fee_is_billed_once_on_the_first_invoice_after_the_trial():
    plan = Plan("PRO", "Pro", Decimal("31.00"), trial_days=14, setup_fee=Decimal("99.00"))
    subscription = _sub(plan)
    trial = subscription.renew(START)

    first_paid = subscription.renew(date(2026, 2, 1))

    assert [price for _, price in _lines(trial)] == [Decimal("0.00")]
    assert [price for _, price in _lines(first_paid)] == [Decimal("31.00"), Decimal("99.00")]
    assert subscription.setup_fee_billed


def test_setup_fee_is_not_billed_again_on_the_next_renewal():
    subscription = _sub(Plan("PRO", "Pro", Decimal("31.00"), setup_fee=Decimal("99.00")))

    first = subscription.renew(START)
    second = subscription.renew(date(2026, 2, 1))

    assert [price for _, price in _lines(first)] == [Decimal("31.00"), Decimal("99.00")]
    assert [price for _, price in _lines(second)] == [Decimal("31.00")]


def test_previewing_does_not_use_up_the_setup_fee():
    plan = Plan("PRO", "Pro", Decimal("31.00"), setup_fee=Decimal("99.00"))
    subscription = _sub(plan)

    assert subscription.preview_renewal(START).subtotal == Decimal("130.00")
    assert subscription.preview_renewal(START).subtotal == Decimal("130.00")


# Coupons


def test_coupon_applies_to_the_given_number_of_renewals():
    subscription = _sub()
    subscription.apply_coupon(Coupon("HALF", percent_off=Decimal("50")), START, periods=1)

    totals = [subscription.renew(date(2026, month, 1)).total for month in (1, 2)]

    assert totals == [Decimal("15.50"), Decimal("31.00")]


def test_preview_shows_the_coupon_discount():
    subscription = _sub()
    subscription.apply_coupon(Coupon("HALF", percent_off=Decimal("50")), START)

    assert subscription.preview_renewal(START).coupon_discount == Decimal("15.50")


def test_second_coupon_is_refused_while_the_first_has_periods_left():
    subscription = _sub()
    subscription.apply_coupon(Coupon("A", percent_off=Decimal("10")), START)

    with pytest.raises(CouponError):
        subscription.apply_coupon(Coupon("B", percent_off=Decimal("10")), START)


def test_coupon_needs_a_valid_coupon_and_at_least_one_period():
    subscription = _sub()

    with pytest.raises(CouponError):
        subscription.apply_coupon(Coupon("OLD", percent_off=Decimal("10"), expires_on=date(2025, 1, 1)), START)
    with pytest.raises(SubscriptionError):
        subscription.apply_coupon(Coupon("A", percent_off=Decimal("10")), START, periods=0)


def test_a_new_coupon_is_accepted_once_the_old_one_is_used_up():
    subscription = _sub()
    subscription.apply_coupon(Coupon("A", percent_off=Decimal("10")), START)
    subscription.renew(START)

    subscription.apply_coupon(Coupon("B", percent_off=Decimal("20")), date(2026, 2, 1))

    assert subscription.renew(date(2026, 2, 1)).total == Decimal("24.80")


# Term, scheduled cancellation and schedule


def test_fixed_term_stops_renewals():
    subscription = _sub(term_periods=2)
    subscription.renew(START)
    subscription.renew(date(2026, 2, 1))

    with pytest.raises(SubscriptionError, match="term of 2"):
        subscription.renew(date(2026, 3, 1))


def test_term_must_be_at_least_one_period():
    with pytest.raises(SubscriptionError):
        _sub(term_periods=0)


def test_scheduled_cancellation_ends_at_the_end_of_the_period():
    subscription = _sub()

    end = subscription.schedule_cancellation(date(2026, 1, 10))

    assert end == date(2026, 1, 31)
    assert subscription.scheduled_end == end
    assert subscription.status is SubscriptionStatus.ACTIVE
    subscription.renew(date(2026, 1, 20))
    with pytest.raises(SubscriptionError, match="ended"):
        subscription.renew(date(2026, 2, 1))


def test_undo_cancellation_lifts_the_end():
    subscription = _sub()
    subscription.schedule_cancellation(START)

    subscription.undo_cancellation()

    assert subscription.scheduled_end is None
    subscription.renew(date(2026, 2, 1))


def test_undo_cancellation_without_one_is_an_error():
    with pytest.raises(SubscriptionError):
        _sub().undo_cancellation()


def test_next_renewal_date_is_the_start_of_the_next_period():
    assert _sub().next_renewal_date(date(2026, 1, 15)) == date(2026, 2, 1)


def test_renewal_schedule_forecasts_the_next_periods():
    schedule = _sub().renewal_schedule(date(2026, 1, 15), 3)

    assert [(r.period_start, r.period_end) for r in schedule] == [
        (date(2026, 1, 1), date(2026, 1, 31)),
        (date(2026, 2, 1), date(2026, 2, 28)),
        (date(2026, 3, 1), date(2026, 3, 31)),
    ]
    assert all(r.totals.total == Decimal("31.00") for r in schedule)


def test_renewal_schedule_stops_at_the_end_of_the_term():
    assert len(_sub(term_periods=2).renewal_schedule(START, 5)) == 2


def test_renewal_schedule_stops_at_a_scheduled_end():
    subscription = _sub()
    subscription.schedule_cancellation(date(2026, 2, 5))

    assert len(subscription.renewal_schedule(START, 6)) == 2


def test_tenure_counts_whole_months():
    subscription = _sub()

    assert subscription.tenure_months(date(2026, 3, 31)) == 2
    assert subscription.tenure_months(date(2026, 3, 1)) == 2
    assert subscription.tenure_months(date(2025, 12, 1)) == 0


def test_plan_change_is_an_upgrade_or_a_downgrade():
    subscription = _sub()

    up = subscription.change_plan(Plan("BIG", "Big", Decimal("62.00")), date(2026, 1, 11))
    down = subscription.change_plan(PRO, date(2026, 1, 11))

    assert up.is_upgrade and not up.is_downgrade
    assert down.is_downgrade and not down.is_upgrade


def test_resume_clears_a_scheduled_end():
    subscription = _sub()
    subscription.pause(date(2026, 1, 10))
    subscription.resume(date(2026, 2, 10))

    assert subscription.scheduled_end is None
