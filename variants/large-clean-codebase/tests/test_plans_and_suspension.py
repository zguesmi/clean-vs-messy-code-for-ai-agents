from datetime import date
from decimal import Decimal

import pytest

from conftest import make_customer
from invoicing import (
    LineItem,
    Order,
    PaymentError,
    Plan,
    Subscription,
    SubscriptionError,
    SubscriptionStatus,
    overdue_renewals,
    reminders_due,
    renewal_invoices,
    suspend_overdue,
)
from ledger_helpers import ACME, ledger_with, make_invoice, make_payment

DAY = date(2026, 3, 2)
PRO = Plan("PRO", "Pro", Decimal("30.00"))


# Payment plans


def test_payment_plan_splits_the_open_amount_into_monthly_payments():
    ledger = ledger_with(make_invoice("INV-1", "100.00"))
    ledger.record_payment(make_payment("10.00", date(2026, 3, 5)))

    plan = ledger.agree_payment_plan("INV-1", 3, date(2026, 4, 15), date(2026, 3, 10))

    assert [(p.number, p.due_date, p.amount) for p in plan] == [
        (1, date(2026, 4, 15), Decimal("30.00")),
        (2, date(2026, 5, 15), Decimal("30.00")),
        (3, date(2026, 6, 15), Decimal("30.00")),
    ]


def test_money_after_the_plan_settles_the_payments_in_order():
    ledger = ledger_with(make_invoice("INV-1", "90.00"))
    ledger.agree_payment_plan("INV-1", 3, date(2026, 4, 15), DAY)
    ledger.record_payment(make_payment("45.00", date(2026, 4, 16)))

    plan = ledger.payment_plan("INV-1")

    assert [(p.paid, p.outstanding, p.is_settled) for p in plan] == [
        (Decimal("30.00"), Decimal("0.00"), True),
        (Decimal("15.00"), Decimal("15.00"), False),
        (Decimal("0.00"), Decimal("30.00"), False),
    ]


def test_payment_plan_of_an_invoice_without_one_is_empty():
    assert ledger_with(make_invoice()).payment_plan("INV-1") == ()


def test_plan_needs_something_open_and_only_one_plan():
    ledger = ledger_with(make_invoice("INV-1", "100.00"))
    ledger.agree_payment_plan("INV-1", 2, date(2026, 4, 1), DAY)

    with pytest.raises(PaymentError, match="already"):
        ledger.agree_payment_plan("INV-1", 2, date(2026, 4, 1), DAY)
    ledger.record_payment(make_payment("100.00"))
    with pytest.raises(PaymentError, match="nothing open"):
        ledger.agree_payment_plan("INV-1", 2, date(2026, 4, 1), date(2026, 3, 25))


def test_reminders_wait_while_the_plan_is_on_track_and_return_when_it_falls_behind():
    ledger = ledger_with(make_invoice("INV-1", "90.00"))
    ledger.agree_payment_plan("INV-1", 3, date(2026, 4, 10), date(2026, 4, 3))

    assert reminders_due(ledger, date(2026, 4, 8)) == ()
    assert len(reminders_due(ledger, date(2026, 4, 11))) == 1
    ledger.record_payment(make_payment("30.00", date(2026, 4, 11)))
    assert reminders_due(ledger, date(2026, 4, 12)) == ()
    assert len(reminders_due(ledger, date(2026, 5, 11))) == 1


# Subscription suspension


def _renewed(ledger, subscription, on):
    invoice = subscription.renew(on)
    ledger.record_invoice(invoice)
    return invoice


def test_renewal_invoices_are_found_by_the_subscription_reference():
    ledger = ledger_with()
    subscription = Subscription(ACME, PRO, date(2026, 1, 1))
    other = Subscription(ACME, PRO, date(2026, 2, 1))
    first = _renewed(ledger, subscription, date(2026, 1, 1))
    _renewed(ledger, other, date(2026, 2, 1))

    assert renewal_invoices(ledger, subscription) == (first,)


def test_overdue_renewals_need_an_open_invoice_past_the_grace_days():
    ledger = ledger_with()
    paying = Subscription(ACME, PRO, date(2026, 1, 1))
    late = Subscription(make_customer("C-2", "Beta", tax_exempt=True), PRO, date(2026, 1, 1))
    _renewed(ledger, paying, date(2026, 1, 1))
    invoice = _renewed(ledger, late, date(2026, 1, 1))
    ledger.record_payment(make_payment("30.00", date(2026, 1, 20)))
    # The invoice is due on 2026-01-31. Seven grace days end on February 7.
    assert overdue_renewals(ledger, [paying, late], date(2026, 2, 7)) == ()
    assert [(sub.customer.customer_id, inv.number) for sub, inv in overdue_renewals(ledger, [paying, late], date(2026, 2, 8))] == [("C-2", invoice.number)]


def test_suspend_overdue_pauses_without_a_credit():
    ledger = ledger_with()
    subscription = Subscription(ACME, PRO, date(2026, 1, 1))
    invoice = _renewed(ledger, subscription, date(2026, 1, 1))
    on = date(2026, 3, 15)

    suspended = suspend_overdue(ledger, [subscription], on)

    assert suspended == (subscription,)
    assert subscription.status is SubscriptionStatus.PAUSED
    assert subscription.paused_on == on and subscription.resume_on is None
    assert suspend_overdue(ledger, [subscription], on) == ()
    subscription.resume(date(2026, 3, 20))
    assert subscription.status is SubscriptionStatus.ACTIVE


def test_suspend_needs_an_active_subscription():
    subscription = Subscription(ACME, PRO, date(2026, 1, 1))
    subscription.cancel(date(2026, 1, 5))

    with pytest.raises(SubscriptionError):
        subscription.suspend(date(2026, 1, 6))


def test_paused_subscription_resumes_on_its_day():
    subscription = Subscription(ACME, PRO, date(2026, 1, 1))
    subscription.pause(date(2026, 1, 10), resume_on=date(2026, 2, 10))

    assert subscription.resume_on == date(2026, 2, 10)
    assert not subscription.apply_scheduled_resume(date(2026, 2, 9))
    assert subscription.apply_scheduled_resume(date(2026, 2, 12))
    assert subscription.is_active
    assert subscription.current_period(date(2026, 2, 10)) == (date(2026, 2, 10), date(2026, 3, 9))
    assert subscription.paused_on is None and subscription.resume_on is None


def test_resume_must_come_after_the_pause():
    subscription = Subscription(ACME, PRO, date(2026, 1, 1))

    with pytest.raises(SubscriptionError):
        subscription.pause(date(2026, 1, 10), resume_on=date(2026, 1, 10))


def test_scheduled_resume_without_a_pause_does_nothing():
    assert not Subscription(ACME, PRO, date(2026, 1, 1)).apply_scheduled_resume(date(2026, 5, 1))


# Order billing and delivery


def _order(shipping_days):
    order = Order(make_customer(tax_exempt=True), order_date=date(2026, 3, 2))
    order.add(LineItem("Chair", Decimal("10.00"), 5, sku="CH-01"))
    order.add(LineItem("Desk", Decimal("100.00"), 1, sku="DK-01"))
    order.confirm()
    for sku, quantity, day in shipping_days:
        order.ship(sku, quantity, day)
    return order


def test_billing_progress_of_a_draft_order_is_all_backorder():
    order = Order(make_customer(tax_exempt=True), order_date=DAY)
    order.add(LineItem("Chair", Decimal("10.00"), 5, sku="CH-01"))

    progress = order.billing_progress()

    assert (progress.ordered, progress.backordered, progress.invoiced, progress.to_bill) == (Decimal("50.00"), Decimal("50.00"), Decimal("0.00"), Decimal("50.00"))


def test_billing_progress_follows_shipping_invoicing_and_cancelling():
    order = _order([("CH-01", 3, DAY), ("DK-01", 1, DAY)])
    order.invoice_shipped(DAY)
    order.ship("CH-01", 1, DAY)

    progress = order.billing_progress()

    assert (progress.ordered, progress.invoiced, progress.shipped_not_invoiced, progress.backordered, progress.cancelled) == (
        Decimal("150.00"), Decimal("130.00"), Decimal("10.00"), Decimal("10.00"), Decimal("0.00"),
    )
    order.close_backorder()
    assert order.billing_progress().cancelled == Decimal("10.00")
    assert order.billing_progress().to_bill == Decimal("10.00")


def test_delivery_performance_counts_late_shipments():
    order = _order([("CH-01", 3, date(2026, 3, 4)), ("CH-01", 2, date(2026, 3, 9)), ("DK-01", 1, date(2026, 3, 10))])

    performance = order.delivery_performance(3)

    assert performance.promised == date(2026, 3, 5)
    assert (performance.on_time, performance.late, performance.max_delay_days) == (1, 2, 5)
    assert not performance.all_on_time


def test_delivery_performance_with_everything_on_time():
    order = _order([("CH-01", 5, date(2026, 3, 3)), ("DK-01", 1, date(2026, 3, 3))])

    assert order.delivery_performance(2).all_on_time
