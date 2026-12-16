from datetime import date
from decimal import Decimal

import pytest

from conftest import DAY, make_customer
from invoicing import Coupon, CouponError, LineItem, Order, OrderError, OrderStatus, Shipment

SHIP_DAY = date(2026, 3, 5)
LATER_DAY = date(2026, 3, 9)


def _confirmed_order(exempt: bool = True) -> Order:
    order = Order(make_customer(tax_exempt=exempt), order_date=DAY, number="ORD-1")
    order.add(LineItem("Notebook", Decimal("2.50"), 4, sku="NB-01"))
    order.add(LineItem("Pen", Decimal("1.20"), 3, sku="PN-01"))
    order.confirm()
    return order


def test_shipment_keeps_its_fields():
    shipment = _confirmed_order().ship("NB-01", 2, SHIP_DAY)

    assert shipment == Shipment("NB-01", 2, SHIP_DAY)
    assert (shipment.sku, shipment.quantity, shipment.shipped_on) == ("NB-01", 2, SHIP_DAY)


def test_shipment_normalizes_the_sku():
    assert Shipment(" nb-01 ", 1, SHIP_DAY).sku == "NB-01"


def test_shipment_rejects_a_zero_quantity():
    with pytest.raises(ValueError):
        Shipment("NB-01", 0, SHIP_DAY)


def test_shipment_rejects_a_fractional_quantity():
    with pytest.raises(TypeError):
        Shipment("NB-01", 1.5, SHIP_DAY)


def test_shipment_rejects_an_empty_sku():
    with pytest.raises(ValueError):
        Shipment("  ", 1, SHIP_DAY)


def test_shipping_part_of_the_goods_makes_the_order_partly_shipped():
    order = _confirmed_order()

    order.ship("NB-01", 4, SHIP_DAY)

    assert order.status is OrderStatus.PARTLY_SHIPPED


def test_shipping_everything_makes_the_order_shipped():
    order = _confirmed_order()

    order.ship("NB-01", 4, SHIP_DAY)
    order.ship("PN-01", 3, SHIP_DAY)

    assert order.status is OrderStatus.SHIPPED


def test_goods_can_ship_in_several_shipments():
    order = _confirmed_order()

    order.ship("NB-01", 1, SHIP_DAY)
    order.ship("NB-01", 3, LATER_DAY)

    assert order.backorder == {"PN-01": 3}
    assert [shipment.shipped_on for shipment in order.shipments] == [SHIP_DAY, LATER_DAY]


def test_shipping_matches_the_sku_in_any_case():
    order = _confirmed_order()

    order.ship("pn-01", 3, SHIP_DAY)

    assert order.backorder == {"NB-01": 4}


def test_backorder_lists_the_units_still_to_ship():
    order = _confirmed_order()

    order.ship("NB-01", 3, SHIP_DAY)

    assert order.backorder == {"NB-01": 1, "PN-01": 3}


def test_backorder_of_a_draft_order_is_empty():
    assert Order(make_customer()).backorder == {}


def test_shipments_of_a_draft_order_are_empty():
    assert Order(make_customer()).shipments == ()


def test_new_confirmed_order_has_everything_on_backorder():
    assert _confirmed_order().backorder == {"NB-01": 4, "PN-01": 3}


def test_cannot_ship_more_than_the_backorder():
    order = _confirmed_order()
    order.ship("NB-01", 3, SHIP_DAY)

    with pytest.raises(OrderError, match="only 1 on backorder"):
        order.ship("NB-01", 2, LATER_DAY)


def test_cannot_ship_goods_that_were_not_ordered():
    with pytest.raises(OrderError, match="no SKU ST-01"):
        _confirmed_order().ship("ST-01", 1, SHIP_DAY)


def test_cannot_ship_before_the_order_is_confirmed():
    order = Order(make_customer())
    order.add(LineItem("Pen", Decimal("1.20"), 1, sku="PN-01"))

    with pytest.raises(OrderError, match="draft"):
        order.ship("PN-01", 1, SHIP_DAY)


def test_cannot_ship_a_cancelled_order():
    order = _confirmed_order()
    order.cancel()

    with pytest.raises(OrderError, match="cancelled"):
        order.ship("NB-01", 1, SHIP_DAY)


def test_cannot_ship_after_the_order_is_complete():
    order = _confirmed_order()
    order.ship("NB-01", 4, SHIP_DAY)
    order.ship("PN-01", 3, SHIP_DAY)

    with pytest.raises(OrderError):
        order.ship("NB-01", 1, LATER_DAY)


def test_cannot_cancel_after_a_shipment():
    order = _confirmed_order()
    order.ship("NB-01", 1, SHIP_DAY)

    with pytest.raises(OrderError, match="partly shipped cannot become cancelled"):
        order.cancel()


def test_cannot_cancel_a_shipped_order():
    order = _confirmed_order()
    order.ship("NB-01", 4, SHIP_DAY)
    order.ship("PN-01", 3, SHIP_DAY)

    with pytest.raises(OrderError):
        order.cancel()


def test_failed_shipment_leaves_the_status_alone():
    order = _confirmed_order()

    with pytest.raises(OrderError):
        order.ship("NB-01", 9, SHIP_DAY)

    assert order.status is OrderStatus.CONFIRMED
    assert order.shipments == ()


def test_lines_with_the_same_sku_ship_together():
    order = Order(make_customer(tax_exempt=True), order_date=DAY)
    order.add(LineItem("Pen", Decimal("1.20"), 2, sku="PN-01"))
    order.add(LineItem("Pen", Decimal("1.00"), 3, sku="PN-01"))
    order.confirm()

    order.ship("PN-01", 5, SHIP_DAY)

    assert order.status is OrderStatus.SHIPPED


# Invoices for shipped goods


def test_invoice_shipped_bills_the_shipped_lines():
    order = _confirmed_order()
    order.ship("NB-01", 4, SHIP_DAY)

    invoice = order.invoice_shipped(SHIP_DAY)

    assert [(line.description, line.quantity) for line in invoice.line_items] == [("Notebook", 4)]
    assert invoice.total == Decimal("10.00")


def test_invoice_shipped_uses_the_order_customer_and_the_given_date():
    order = _confirmed_order()
    order.ship("NB-01", 1, SHIP_DAY)

    invoice = order.invoice_shipped(LATER_DAY)

    assert invoice.customer == order.customer
    assert invoice.issue_date == LATER_DAY


def test_invoice_shipped_numbers_invoices_from_the_order_number():
    order = _confirmed_order()
    order.ship("NB-01", 1, SHIP_DAY)
    first = order.invoice_shipped(SHIP_DAY)
    order.ship("NB-01", 1, LATER_DAY)
    second = order.invoice_shipped(LATER_DAY)

    assert (first.number, second.number) == ("ORD-1-01", "ORD-1-02")


def test_invoice_shipped_of_an_order_without_number_uses_a_plain_prefix():
    order = Order(make_customer(), order_date=DAY)
    order.add(LineItem("Pen", Decimal("1.20"), 1, sku="PN-01"))
    order.confirm()
    order.ship("PN-01", 1, SHIP_DAY)

    assert order.invoice_shipped(SHIP_DAY).number == "INV-01"


def test_invoice_shipped_bills_only_the_shipped_quantity():
    order = _confirmed_order()
    order.ship("NB-01", 3, SHIP_DAY)

    invoice = order.invoice_shipped(SHIP_DAY)

    assert invoice.line_items == (LineItem("Notebook", Decimal("2.50"), 3, sku="NB-01"),)


def test_invoice_shipped_does_not_bill_the_same_goods_twice():
    order = _confirmed_order()
    order.ship("NB-01", 3, SHIP_DAY)
    order.invoice_shipped(SHIP_DAY)
    order.ship("NB-01", 1, LATER_DAY)

    second = order.invoice_shipped(LATER_DAY)

    assert [(line.description, line.quantity) for line in second.line_items] == [("Notebook", 1)]


def test_invoice_shipped_bills_several_skus_in_order_line_order():
    order = _confirmed_order()
    order.ship("PN-01", 2, SHIP_DAY)
    order.ship("NB-01", 1, SHIP_DAY)

    invoice = order.invoice_shipped(SHIP_DAY)

    assert [(line.sku, line.quantity) for line in invoice.line_items] == [("NB-01", 1), ("PN-01", 2)]


def test_invoice_shipped_fails_when_nothing_shipped():
    with pytest.raises(OrderError, match="no shipped goods"):
        _confirmed_order().invoice_shipped(SHIP_DAY)


def test_invoice_shipped_fails_when_everything_is_billed():
    order = _confirmed_order()
    order.ship("NB-01", 1, SHIP_DAY)
    order.invoice_shipped(SHIP_DAY)

    with pytest.raises(OrderError, match="no shipped goods"):
        order.invoice_shipped(LATER_DAY)


def test_invoice_shipped_fails_for_a_draft_order():
    order = Order(make_customer())

    with pytest.raises(OrderError):
        order.invoice_shipped(SHIP_DAY)


def test_invoice_shipped_taxes_like_the_order():
    order = _confirmed_order(exempt=False)
    order.ship("NB-01", 4, SHIP_DAY)
    order.ship("PN-01", 3, SHIP_DAY)

    invoice = order.invoice_shipped(SHIP_DAY)

    assert invoice.totals == order.totals


def test_invoice_for_the_whole_order_carries_the_coupon():
    order = Order(make_customer(tax_exempt=True), order_date=DAY, number="ORD-2")
    order.add(LineItem("Notebook", Decimal("2.50"), 4, sku="NB-01"))
    order.apply_coupon(Coupon("SAVE", amount_off=Decimal("1.00")))
    order.confirm()
    order.ship("NB-01", 4, SHIP_DAY)

    invoice = order.invoice_shipped(SHIP_DAY)

    assert invoice.coupon == order.coupon
    assert invoice.total == Decimal("9.00")


def test_invoice_for_part_of_the_order_leaves_the_coupon_out():
    order = Order(make_customer(tax_exempt=True), order_date=DAY, number="ORD-2")
    order.add(LineItem("Notebook", Decimal("2.50"), 4, sku="NB-01"))
    order.apply_coupon(Coupon("SAVE", amount_off=Decimal("1.00")))
    order.confirm()
    order.ship("NB-01", 2, SHIP_DAY)

    invoice = order.invoice_shipped(SHIP_DAY)

    assert invoice.coupon is None
    assert invoice.total == Decimal("5.00")


def test_invoice_for_the_rest_of_the_order_leaves_the_coupon_out():
    order = Order(make_customer(tax_exempt=True), order_date=DAY, number="ORD-2")
    order.add(LineItem("Notebook", Decimal("2.50"), 4, sku="NB-01"))
    order.apply_coupon(Coupon("SAVE", amount_off=Decimal("1.00")))
    order.confirm()
    order.ship("NB-01", 2, SHIP_DAY)
    order.invoice_shipped(SHIP_DAY)
    order.ship("NB-01", 2, LATER_DAY)

    assert order.invoice_shipped(LATER_DAY).coupon is None


def test_invoice_fails_when_the_order_coupon_expired_before_the_invoice_date():
    order = Order(make_customer(tax_exempt=True), order_date=DAY)
    order.add(LineItem("Notebook", Decimal("2.50"), 1, sku="NB-01"))
    order.apply_coupon(Coupon("SOON", amount_off=Decimal("1.00"), expires_on=DAY))
    order.confirm()
    order.ship("NB-01", 1, SHIP_DAY)

    with pytest.raises(CouponError):
        order.invoice_shipped(SHIP_DAY)


def test_invoice_splits_lines_that_share_a_sku_at_their_own_prices():
    order = Order(make_customer(tax_exempt=True), order_date=DAY, number="ORD-3")
    order.add(LineItem("Pen", Decimal("1.20"), 2, sku="PN-01"))
    order.add(LineItem("Pen", Decimal("1.00"), 3, sku="PN-01"))
    order.confirm()
    order.ship("PN-01", 3, SHIP_DAY)
    first = order.invoice_shipped(SHIP_DAY)
    order.ship("PN-01", 2, LATER_DAY)
    second = order.invoice_shipped(LATER_DAY)

    assert [(line.unit_price, line.quantity) for line in first.line_items] == [
        (Decimal("1.20"), 2),
        (Decimal("1.00"), 1),
    ]
    assert [(line.unit_price, line.quantity) for line in second.line_items] == [(Decimal("1.00"), 2)]
    assert first.total + second.total == order.total
