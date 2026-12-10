from datetime import date
from decimal import Decimal

import pytest

from conftest import make_customer
from invoicing import (
    BillingPeriod,
    CreditNote,
    CustomerTier,
    Invoice,
    InvoicingError,
    Plan,
    PlanChange,
    Subscription,
    SubscriptionError,
    SubscriptionStatus,
    TaxCategory,
    UnknownJurisdictionError,
)

START = date(2026, 2, 1)
PRO = Plan("PRO", "Pro", Decimal("28.00"))
BIG = Plan("BIG", "Big", Decimal("56.00"))
SMALL = Plan("SMALL", "Small", Decimal("14.00"))
YEARLY = Plan("YEAR", "Yearly", Decimal("280.00"), BillingPeriod.YEARLY)


def _subscription(plan=PRO, start=START, **customer_args) -> Subscription:
    customer_args.setdefault("tax_exempt", True)
    return Subscription(make_customer(**customer_args), plan, start)


# Creation and periods


def test_new_subscription_is_active_and_not_renewed():
    subscription = _subscription()

    assert subscription.status is SubscriptionStatus.ACTIVE
    assert subscription.renewal_count == 0


def test_subscription_keeps_its_fields():
    customer = make_customer()

    subscription = Subscription(customer, PRO, START)

    assert subscription.customer == customer
    assert subscription.plan == PRO
    assert subscription.start_date == START


def test_subscription_for_an_unknown_jurisdiction_fails_at_creation():
    with pytest.raises(UnknownJurisdictionError):
        Subscription(make_customer(country="JP"), PRO, START)


def test_subscription_for_a_tax_exempt_customer_in_an_unknown_jurisdiction_is_fine():
    assert _subscription(country="JP").status is SubscriptionStatus.ACTIVE


def test_subscription_reference_names_customer_and_start_date():
    assert _subscription().reference == "SUB-C-1-20260201"


@pytest.mark.parametrize(
    "day, expected",
    [
        (date(2026, 2, 1), (date(2026, 2, 1), date(2026, 2, 28))),
        (date(2026, 2, 28), (date(2026, 2, 1), date(2026, 2, 28))),
        (date(2026, 3, 1), (date(2026, 3, 1), date(2026, 3, 31))),
        (date(2026, 12, 31), (date(2026, 12, 1), date(2026, 12, 31))),
        (date(2027, 1, 1), (date(2027, 1, 1), date(2027, 1, 31))),
    ],
)
def test_monthly_periods_follow_the_calendar_months_of_the_start_day(day, expected):
    assert _subscription().current_period(day) == expected


def test_monthly_periods_start_on_the_day_of_the_start_date():
    subscription = _subscription(start=date(2026, 1, 15))

    assert subscription.current_period(date(2026, 3, 14)) == (date(2026, 2, 15), date(2026, 3, 14))
    assert subscription.current_period(date(2026, 3, 15)) == (date(2026, 3, 15), date(2026, 4, 14))


def test_periods_of_a_subscription_that_starts_at_month_end_keep_the_end_of_the_month():
    subscription = _subscription(start=date(2026, 1, 31))

    assert subscription.current_period(date(2026, 2, 28)) == (date(2026, 2, 28), date(2026, 3, 30))
    assert subscription.current_period(date(2026, 3, 31)) == (date(2026, 3, 31), date(2026, 4, 29))


def test_yearly_periods_last_a_year():
    subscription = _subscription(YEARLY, start=date(2026, 3, 10))

    assert subscription.current_period(date(2026, 3, 10)) == (date(2026, 3, 10), date(2027, 3, 9))
    assert subscription.current_period(date(2027, 3, 9)) == (date(2026, 3, 10), date(2027, 3, 9))
    assert subscription.current_period(date(2027, 3, 10)) == (date(2027, 3, 10), date(2028, 3, 9))


def test_yearly_periods_handle_leap_day_starts():
    subscription = _subscription(YEARLY, start=date(2024, 2, 29))

    assert subscription.current_period(date(2025, 2, 28)) == (date(2025, 2, 28), date(2026, 2, 27))


def test_current_period_before_the_start_fails():
    with pytest.raises(SubscriptionError, match="before the subscription starts"):
        _subscription().current_period(date(2026, 1, 31))


def test_subscription_error_is_an_invoicing_error():
    assert issubclass(SubscriptionError, InvoicingError)


# Renewal


def test_renew_returns_an_invoice_for_the_period_of_the_day():
    subscription = _subscription()

    invoice = subscription.renew(date(2026, 3, 1))

    assert isinstance(invoice, Invoice)
    assert invoice.issue_date == date(2026, 3, 1)
    assert invoice.customer == subscription.customer
    assert [(line.description, line.quantity) for line in invoice.line_items] == [
        ("Pro 2026-03-01 to 2026-03-31", 1)
    ]
    assert invoice.total == Decimal("28.00")


def test_renew_counts_renewals_and_numbers_the_invoices():
    subscription = _subscription()

    first = subscription.renew(date(2026, 3, 1))
    second = subscription.renew(date(2026, 4, 1))

    assert subscription.renewal_count == 2
    assert (first.number, second.number) == ("SUB-C-1-20260201-R001", "SUB-C-1-20260201-R002")


def test_renewal_line_carries_the_plan_code_and_tax_category():
    plan = Plan("BOOKS", "Book club", Decimal("100.00"), tax_category=TaxCategory.REDUCED)

    line = _subscription(plan).renew(date(2026, 3, 1)).line_items[0]

    assert line.sku == "BOOKS"
    assert line.tax_category is TaxCategory.REDUCED


def test_renewal_invoice_charges_tax():
    # 28.00 at 19% is 5.32
    invoice = _subscription(tax_exempt=False).renew(date(2026, 3, 1))

    assert invoice.tax == Decimal("5.32")
    assert invoice.total == Decimal("33.32")


def test_yearly_renewal_charges_the_yearly_price():
    invoice = _subscription(YEARLY).renew(date(2027, 2, 1))

    assert invoice.total == Decimal("280.00")
    assert invoice.line_items[0].description == "Yearly 2027-02-01 to 2028-01-31"


def test_preview_renewal_gives_the_totals_of_the_invoice():
    subscription = _subscription(tax_exempt=False)

    preview = subscription.preview_renewal(date(2026, 3, 1))

    assert preview == subscription.renew(date(2026, 3, 1)).totals


def test_preview_renewal_charges_tax():
    totals = _subscription(tax_exempt=False).preview_renewal(date(2026, 3, 1))

    assert totals.subtotal == Decimal("28.00")
    assert totals.tax == Decimal("5.32")
    assert totals.total == Decimal("33.32")


def test_preview_renewal_does_not_renew():
    subscription = _subscription()

    subscription.preview_renewal(date(2026, 3, 1))

    assert subscription.renewal_count == 0


def test_preview_renewal_applies_the_tier_discount():
    totals = _subscription(tier=CustomerTier.GOLD).preview_renewal(date(2026, 3, 1))

    assert totals.tier_discount == Decimal("2.80")
    assert totals.total == Decimal("25.20")


def test_renew_before_the_start_fails():
    with pytest.raises(SubscriptionError):
        _subscription().renew(date(2026, 1, 15))


def test_failed_renewal_does_not_count():
    subscription = _subscription()

    with pytest.raises(SubscriptionError):
        subscription.renew(date(2026, 1, 15))

    assert subscription.renewal_count == 0


@pytest.mark.parametrize("method", ["renew", "preview_renewal"])
def test_paused_subscription_does_not_bill(method):
    subscription = _subscription()
    subscription.pause(date(2026, 2, 10))

    with pytest.raises(SubscriptionError, match="paused subscription cannot renew"):
        getattr(subscription, method)(date(2026, 3, 1))


@pytest.mark.parametrize("method", ["renew", "preview_renewal"])
def test_cancelled_subscription_does_not_bill(method):
    subscription = _subscription()
    subscription.cancel(date(2026, 2, 10))

    with pytest.raises(SubscriptionError, match="cancelled subscription cannot renew"):
        getattr(subscription, method)(date(2026, 3, 1))


# Cancel and pause


def test_cancel_returns_a_credit_note_for_the_unused_days():
    subscription = _subscription()

    credit_note = subscription.cancel(date(2026, 2, 10))

    assert isinstance(credit_note, CreditNote)
    assert credit_note.customer == subscription.customer
    assert credit_note.issue_date == date(2026, 2, 10)
    assert credit_note.invoice_number == ""
    assert credit_note.reason == "Subscription cancelled"
    assert 0 < credit_note.totals.subtotal < Decimal("28.00")


def test_cancel_ends_the_subscription():
    subscription = _subscription()

    subscription.cancel(date(2026, 2, 10))

    assert subscription.status is SubscriptionStatus.CANCELLED


def test_credit_note_has_one_line_for_the_plan():
    credit_note = _subscription().cancel(date(2026, 2, 10))

    (line,) = credit_note.line_items
    assert line.description == "Unused days of Pro"
    assert line.sku == "PRO"
    assert line.quantity == 1


def test_credit_note_numbers_count_up_per_subscription():
    first = _subscription()
    first_note = first.pause(date(2026, 2, 10))
    first.resume(date(2026, 2, 20))
    second_note = first.pause(date(2026, 2, 25))

    assert (first_note.number, second_note.number) == ("CN-SUB-C-1-20260201-01", "CN-SUB-C-1-20260201-02")


def test_credit_for_a_later_day_is_smaller():
    early = _subscription().cancel(date(2026, 2, 5)).totals.subtotal
    middle = _subscription().cancel(date(2026, 2, 15)).totals.subtotal
    late = _subscription().cancel(date(2026, 2, 25)).totals.subtotal

    assert early > middle > late > 0


def test_credit_on_the_last_day_of_the_period_is_the_smallest():
    last_day = _subscription().cancel(date(2026, 2, 28)).totals.subtotal
    day_before = _subscription().cancel(date(2026, 2, 27)).totals.subtotal

    assert Decimal("0.00") <= last_day < day_before


def test_credit_is_for_the_period_that_contains_the_day():
    subscription = _subscription()

    credit_note = subscription.cancel(date(2026, 3, 15))

    assert 0 < credit_note.totals.subtotal < Decimal("28.00")


def test_credit_note_of_a_taxed_customer_returns_the_tax_too():
    credit_note = _subscription(tax_exempt=False).cancel(date(2026, 2, 10))

    assert credit_note.totals.tax > 0
    assert credit_note.total > credit_note.totals.subtotal


def test_cancel_before_the_start_fails():
    subscription = _subscription()

    with pytest.raises(SubscriptionError):
        subscription.cancel(date(2026, 1, 20))

    assert subscription.status is SubscriptionStatus.ACTIVE


def test_cancel_twice_fails():
    subscription = _subscription()
    subscription.cancel(date(2026, 2, 10))

    with pytest.raises(SubscriptionError, match="cancelled subscription cannot end its period"):
        subscription.cancel(date(2026, 2, 11))


def test_pause_gives_the_same_credit_as_cancel_on_the_same_day():
    paused = _subscription().pause(date(2026, 2, 10))
    cancelled = _subscription().cancel(date(2026, 2, 10))

    assert paused.totals.subtotal == cancelled.totals.subtotal
    assert paused.reason == "Subscription paused"


def test_pause_stops_billing_until_resume():
    subscription = _subscription()

    subscription.pause(date(2026, 2, 10))

    assert subscription.status is SubscriptionStatus.PAUSED


def test_pause_twice_fails():
    subscription = _subscription()
    subscription.pause(date(2026, 2, 10))

    with pytest.raises(SubscriptionError):
        subscription.pause(date(2026, 2, 11))


def test_cancelled_subscription_cannot_pause():
    subscription = _subscription()
    subscription.cancel(date(2026, 2, 10))

    with pytest.raises(SubscriptionError):
        subscription.pause(date(2026, 2, 11))


def test_resume_activates_the_subscription_and_starts_a_new_period():
    subscription = _subscription()
    subscription.pause(date(2026, 2, 10))

    result = subscription.resume(date(2026, 3, 20))

    assert result is None
    assert subscription.status is SubscriptionStatus.ACTIVE
    assert subscription.current_period(date(2026, 3, 25)) == (date(2026, 3, 20), date(2026, 4, 19))


def test_subscription_bills_again_after_resume():
    subscription = _subscription()
    subscription.pause(date(2026, 2, 10))
    subscription.resume(date(2026, 3, 20))

    invoice = subscription.renew(date(2026, 3, 20))

    assert invoice.line_items[0].description == "Pro 2026-03-20 to 2026-04-19"


def test_active_subscription_cannot_resume():
    with pytest.raises(SubscriptionError, match="active subscription cannot resume"):
        _subscription().resume(date(2026, 2, 10))


def test_cancelled_subscription_cannot_resume():
    subscription = _subscription()
    subscription.cancel(date(2026, 2, 10))

    with pytest.raises(SubscriptionError):
        subscription.resume(date(2026, 2, 12))


# Plan changes


def test_change_plan_returns_credit_charge_and_net():
    subscription = _subscription()

    change = subscription.change_plan(BIG, date(2026, 2, 10))

    assert isinstance(change, PlanChange)
    assert change.credit > 0
    assert change.charge == 2 * change.credit
    assert change.net == change.charge - change.credit == change.credit


def test_change_to_a_cheaper_plan_has_a_negative_net():
    change = _subscription().change_plan(SMALL, date(2026, 2, 10))

    assert change.charge == change.credit / 2
    assert change.net == -change.charge
    assert change.net < 0


def test_change_plan_moves_the_subscription_to_the_new_plan():
    subscription = _subscription()

    subscription.change_plan(BIG, date(2026, 2, 10))

    assert subscription.plan == BIG


def test_renewal_after_a_plan_change_charges_the_new_price():
    subscription = _subscription()
    subscription.change_plan(BIG, date(2026, 2, 10))

    assert subscription.renew(date(2026, 3, 1)).total == Decimal("56.00")


def test_plan_change_amounts_shrink_as_the_period_goes_on():
    early = _subscription().change_plan(BIG, date(2026, 2, 3))
    late = _subscription().change_plan(BIG, date(2026, 2, 24))

    assert early.credit > late.credit > 0
    assert early.charge > late.charge > 0


def test_change_to_the_same_plan_fails():
    with pytest.raises(SubscriptionError, match="on plan PRO already"):
        _subscription().change_plan(PRO, date(2026, 2, 10))


def test_change_to_a_plan_with_another_billing_period_fails():
    subscription = _subscription()

    with pytest.raises(SubscriptionError, match="keep the billing period"):
        subscription.change_plan(YEARLY, date(2026, 2, 10))

    assert subscription.plan == PRO


def test_paused_subscription_cannot_change_plan():
    subscription = _subscription()
    subscription.pause(date(2026, 2, 10))

    with pytest.raises(SubscriptionError):
        subscription.change_plan(BIG, date(2026, 2, 12))


def test_change_plan_before_the_start_fails():
    with pytest.raises(SubscriptionError):
        _subscription().change_plan(BIG, date(2026, 1, 20))


def test_cancel_after_a_plan_change_credits_the_new_plan():
    subscription = _subscription()
    subscription.change_plan(BIG, date(2026, 2, 5))

    credit_note = subscription.cancel(date(2026, 2, 20))

    assert credit_note.line_items[0].description == "Unused days of Big"
    assert 0 < credit_note.totals.subtotal < Decimal("56.00")


def test_subscription_status_has_three_members():
    assert {status.name for status in SubscriptionStatus} == {"ACTIVE", "PAUSED", "CANCELLED"}
