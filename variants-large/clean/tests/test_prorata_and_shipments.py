from datetime import date
from decimal import Decimal

import pytest

from conftest import make_customer
from invoicing import (
    AllocationStrategy,
    LineItem,
    Order,
    Plan,
    Subscription,
    SubscriptionError,
    SubscriptionStatus,
)
from ledger_helpers import ledger_with, make_invoice, make_payment

DAY = date(2026, 3, 2)


def test_pro_rata_spreads_a_payment_over_the_open_invoices_by_their_open_amounts():
    ledger = ledger_with(make_invoice("INV-1", "100.00"), make_invoice("INV-2", "300.00", issue_date=date(2026, 3, 3)))

    allocations = ledger.record_payment(make_payment("200.00"), AllocationStrategy.PRO_RATA)

    assert [(a.invoice_number, a.amount) for a in allocations] == [("INV-1", Decimal("50.00")), ("INV-2", Decimal("150.00"))]


def test_pro_rata_pays_the_named_invoice_first():
    from invoicing import Payment

    ledger = ledger_with(make_invoice("INV-1", "100.00"), make_invoice("INV-2", "100.00"), make_invoice("INV-3", "200.00"))

    allocations = ledger.record_payment(Payment("C-1", Decimal("160.00"), date(2026, 3, 20), invoice_number="INV-3"), AllocationStrategy.PRO_RATA)

    assert [(a.invoice_number, a.amount) for a in allocations] == [("INV-3", Decimal("160.00"))]


def test_pro_rata_rounds_so_that_the_shares_add_up_and_never_exceed_the_open_amounts():
    ledger = ledger_with(make_invoice("INV-1", "10.00"), make_invoice("INV-2", "10.00"), make_invoice("INV-3", "10.00"))

    allocations = ledger.record_payment(make_payment("10.00"), AllocationStrategy.PRO_RATA)

    assert sum(a.amount for a in allocations) == Decimal("10.00")
    assert sorted(a.amount for a in allocations) == [Decimal("3.33"), Decimal("3.33"), Decimal("3.34")]


def test_pro_rata_with_more_money_than_open_pays_everything_and_leaves_credit():
    ledger = ledger_with(make_invoice("INV-1", "10.00"), make_invoice("INV-2", "30.00"))

    allocations = ledger.record_payment(make_payment("100.00"), AllocationStrategy.PRO_RATA)

    assert [a.amount for a in allocations] == [Decimal("10.00"), Decimal("30.00")]
    assert ledger.unapplied_credit("C-1") == Decimal("60.00")


def _order():
    order = Order(make_customer(tax_exempt=True), order_date=DAY)
    order.add(LineItem("Chair", Decimal("10.00"), 3, sku="CH-01"))
    order.add(LineItem("Chair", Decimal("12.00"), 3, sku="CH-01"))
    order.add(LineItem("Desk", Decimal("100.00"), 1, sku="DK-01"))
    order.confirm()
    return order


def test_uninvoiced_shipments_show_what_each_shipment_still_waits_for():
    order = _order()
    order.ship("CH-01", 2, date(2026, 3, 4))
    order.invoice_shipped(date(2026, 3, 5))
    order.ship("CH-01", 3, date(2026, 3, 6))
    order.ship("DK-01", 1, date(2026, 3, 7))

    waiting = order.uninvoiced_shipments()

    assert [(w.sku, w.shipped_on, w.quantity, w.value) for w in waiting] == [
        ("CH-01", date(2026, 3, 6), 3, Decimal("34.00")),
        ("DK-01", date(2026, 3, 7), 1, Decimal("100.00")),
    ]


def test_a_partly_billed_shipment_shows_only_its_open_units():
    order = _order()
    order.ship("CH-01", 4, date(2026, 3, 4))
    order.invoice_shipped(date(2026, 3, 5))
    order.ship("CH-01", 2, date(2026, 3, 6))

    assert [(w.shipped_on, w.quantity, w.value) for w in order.uninvoiced_shipments()] == [(date(2026, 3, 6), 2, Decimal("24.00"))]


def test_a_draft_order_has_no_shipments_to_bill_or_count():
    order = Order(make_customer(tax_exempt=True), order_date=DAY)
    order.add(LineItem("Chair", Decimal("10.00"), 1, sku="CH-01"))

    assert (order.uninvoiced_shipments(), order.shipping_days(), order.units_shipped_on(DAY), order.fraction_shipped) == ((), (), 0, Decimal("0.0000"))


def test_shipping_days_and_units_per_day():
    order = _order()
    order.ship("CH-01", 2, date(2026, 3, 4))
    order.ship("DK-01", 1, date(2026, 3, 4))
    order.ship("CH-01", 1, date(2026, 3, 9))

    assert order.shipping_days() == (date(2026, 3, 4), date(2026, 3, 9))
    assert (order.units_shipped_on(date(2026, 3, 4)), order.units_shipped_on(date(2026, 3, 5))) == (3, 0)


def test_fraction_shipped_counts_cancelled_units_out():
    order = _order()
    order.ship("CH-01", 3, DAY)

    assert order.fraction_shipped == Decimal("0.4286")
    order.close_backorder()
    assert order.fraction_shipped == Decimal("1.0000")


def test_daily_rate_is_the_period_price_over_its_days():
    subscription = Subscription(make_customer(tax_exempt=True), Plan("PRO", "Pro", Decimal("31.00")), date(2026, 1, 1))

    assert subscription.daily_rate(date(2026, 1, 10)) == Decimal("1.00")
    assert subscription.daily_rate(date(2026, 2, 10)) == Decimal("1.11")


def test_a_cancelled_subscription_can_be_reactivated_within_the_window():
    subscription = Subscription(make_customer(tax_exempt=True), Plan("PRO", "Pro", Decimal("30.00")), date(2026, 1, 1))
    subscription.cancel(date(2026, 1, 10))

    subscription.reactivate(date(2026, 2, 5))

    assert subscription.status is SubscriptionStatus.ACTIVE and subscription.ended_on is None
    assert subscription.current_period(date(2026, 2, 20)) == (date(2026, 2, 5), date(2026, 3, 4))


def test_reactivation_errors():
    subscription = Subscription(make_customer(tax_exempt=True), Plan("PRO", "Pro", Decimal("30.00")), date(2026, 1, 1))
    with pytest.raises(SubscriptionError, match="active subscription cannot be reactivated"):
        subscription.reactivate(date(2026, 2, 1))
    subscription.cancel(date(2026, 1, 10))

    with pytest.raises(SubscriptionError, match="more than 30 days ago"):
        subscription.reactivate(date(2026, 2, 10))
    subscription.reactivate(date(2026, 2, 10), within_days=31)
