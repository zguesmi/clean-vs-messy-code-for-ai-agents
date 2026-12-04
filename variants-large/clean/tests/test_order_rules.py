from datetime import date
from decimal import Decimal

import pytest

from conftest import make_customer
from invoicing import (
    Bundle,
    Catalog,
    LineItem,
    Order,
    OrderError,
    OrderStatus,
    Product,
    ShippingRates,
    UnknownProductError,
    DEFAULT_SHIPPING_RATES,
)

DAY = date(2026, 3, 2)
CUSTOMER = make_customer(tax_exempt=True)
PEN = Product("PN-01", "Pen", Decimal("1.20"), weight_grams=20)
BOX = Product("BX-06", "Pen box", Decimal("6.00"), min_order_quantity=2, order_multiple=2, weight_grams=150)


def _order(**options):
    return Order(CUSTOMER, order_date=DAY, **options)


def _confirmed(*lines, **options):
    order = _order(**options)
    for line in lines:
        order.add(line)
    order.confirm()
    return order


def _line(sku="CH-01", price="10.00", quantity=3, weight=0):
    return LineItem(f"Item {sku}", Decimal(price), quantity, sku=sku, weight_grams=weight)


def test_order_keeps_references_and_notes():
    order = _order(purchase_order=" PO-9 ", notes=" Leave at the door ")

    assert (order.purchase_order, order.notes) == ("PO-9", "Leave at the door")


def test_discontinued_product_cannot_be_added():
    with pytest.raises(OrderError, match="no longer sold"):
        _order().add_product(PEN.discontinued(), 1)


def test_quantity_rules_are_checked_on_confirm():
    order = _order()
    order.add_product(BOX, 3)

    with pytest.raises(OrderError, match="multiples of 2"):
        order.confirm()


def test_quantity_below_the_minimum_stops_the_order():
    order = _order()
    order.add_product(Product("BX-04", "Box", Decimal("1.00"), min_order_quantity=4), 3)

    with pytest.raises(OrderError, match="at least 4"):
        order.confirm()


def test_quantity_rules_look_at_the_total_of_all_lines_of_a_sku():
    order = _order()
    order.add_product(BOX, 1)
    order.add_product(BOX, 1)

    order.confirm()

    assert order.status is OrderStatus.CONFIRMED


def test_price_list_break_prices_follow_the_quantity():
    from invoicing import PriceList

    prices = PriceList({}, breaks={"PN-01": [(5, Decimal("1.00"))]})
    order = _order()

    assert order.add_product(PEN, 4, prices).unit_price == Decimal("1.20")
    assert order.add_product(PEN, 5, prices).unit_price == Decimal("1.00")


def test_price_list_validity_follows_the_order_date():
    from invoicing import PriceList

    prices = PriceList({"PN-01": Decimal("1.00")}, valid_until=date(2026, 3, 1))

    assert _order().add_product(PEN, 1, prices).unit_price == Decimal("1.20")


def test_update_quantity_replaces_the_line():
    order = _order()
    order.add(_line("CH-01", quantity=3))

    new_line = order.update_quantity(" ch-01 ", 5)

    assert new_line.quantity == 5
    assert order.line_items == (new_line,)


def test_update_quantity_needs_exactly_one_line_with_the_sku():
    order = _order()
    order.add(_line("CH-01"))
    order.add(_line("CH-01"))

    with pytest.raises(OrderError):
        order.update_quantity("CH-01", 1)
    with pytest.raises(OrderError):
        order.update_quantity("XX-01", 1)


def test_update_quantity_needs_a_draft():
    order = _confirmed(_line())

    with pytest.raises(OrderError):
        order.update_quantity("CH-01", 1)


def test_merge_duplicate_lines_joins_equal_lines():
    order = _order()
    order.add(_line("CH-01", quantity=2))
    order.add(_line("CH-01", quantity=3))

    order.merge_duplicate_lines()

    assert [line.quantity for line in order.line_items] == [5]


def test_order_weight_adds_the_weight_of_all_units():
    order = _order()
    order.add(_line("A", weight=100, quantity=2))
    order.add(_line("B", weight=5, quantity=10))

    assert order.total_weight_grams == 250


def test_promised_date_skips_weekends():
    assert _order().promised_date(3) == date(2026, 3, 5)
    assert _order().promised_date(5) == date(2026, 3, 9)


def test_cancel_keeps_the_reason():
    order = _order()

    order.cancel("  Customer changed mind ")

    assert order.cancel_reason == "Customer changed mind"


def test_order_has_no_cancel_reason_by_default():
    assert _order().cancel_reason == ""


def test_too_many_lines_stop_the_order():
    order = _order()
    for number in range(101):
        order.add(_line(f"SKU-{number}", quantity=1))

    with pytest.raises(OrderError, match="at most 100 lines"):
        order.confirm()


def test_too_many_units_on_a_line_stop_the_order():
    order = _order(customer_limit=None) if False else Order(make_customer(credit_limit=Decimal("1000000")), order_date=DAY)
    order.add(_line(quantity=10000, price="0.01"))

    with pytest.raises(OrderError, match="more than 9999 units"):
        order.confirm()


def test_shipment_keeps_its_tracking_number():
    order = _confirmed(_line(quantity=3))

    shipment = order.ship("CH-01", 1, DAY, tracking=" 1Z999 ")

    assert shipment.tracking == "1Z999"


def test_ship_available_ships_what_stock_allows():
    order = _confirmed(_line("A", quantity=5), _line("B", quantity=2), _line("C", quantity=4))

    shipments = order.ship_available({"a": 3, "B": 10, "C": 0}, date(2026, 3, 5))

    assert [(s.sku, s.quantity) for s in shipments] == [("A", 3), ("B", 2)]
    assert order.backorder == {"A": 2, "C": 4}
    assert order.status is OrderStatus.PARTLY_SHIPPED


def test_ship_available_with_no_stock_ships_nothing_and_keeps_the_status():
    order = _confirmed(_line(quantity=2))

    assert order.ship_available({}, DAY) == ()
    assert order.status is OrderStatus.CONFIRMED


def test_ship_available_completes_the_order_when_stock_covers_everything():
    order = _confirmed(_line(quantity=2))

    order.ship_available({"CH-01": 99}, DAY)

    assert order.status is OrderStatus.SHIPPED


def test_close_backorder_cancels_the_rest_and_completes_the_order():
    order = _confirmed(_line("A", quantity=5), _line("B", quantity=2))
    order.ship("A", 3, DAY)

    closed = order.close_backorder()

    assert closed == {"A": 2, "B": 2}
    assert order.backorder == {}
    assert order.status is OrderStatus.SHIPPED


def test_close_backorder_before_any_shipment_is_an_error():
    with pytest.raises(OrderError, match="not shipped"):
        _confirmed(_line()).close_backorder()


def test_after_closing_the_backorder_only_shipped_goods_are_invoiced():
    order = _confirmed(_line("A", quantity=5, price="10.00"))
    order.ship("A", 3, DAY)
    order.close_backorder()

    invoice = order.invoice_shipped(DAY)

    assert invoice.total == Decimal("30.00")


def test_a_percent_coupon_is_not_carried_when_part_of_the_order_was_cancelled():
    from invoicing import Coupon

    order = _order()
    order.add(_line("A", quantity=4))
    order.apply_coupon(Coupon("TEN", percent_off=Decimal("10")))
    order.confirm()
    order.ship("A", 2, DAY)
    order.close_backorder()

    assert order.invoice_shipped(DAY).coupon is None


def test_picking_list_expands_bundles_into_components():
    catalog = Catalog([PEN, Product("NB-01", "Notebook", Decimal("2.50"))])
    catalog.add_bundle(Bundle("SET-1", "Desk set", [(catalog.get("NB-01"), 2), (PEN, 1)], Decimal("5.00")))
    order = _confirmed(_line("SET-1", quantity=3), _line("PN-01", quantity=2))

    assert order.picking_list(catalog) == {"NB-01": 6, "PN-01": 5}


def test_picking_list_only_holds_goods_on_backorder():
    catalog = Catalog([PEN])
    order = _confirmed(_line("PN-01", quantity=5))
    order.ship("PN-01", 3, DAY)

    assert order.picking_list(catalog) == {"PN-01": 2}


def test_picking_list_needs_every_sku_in_the_catalog():
    with pytest.raises(UnknownProductError):
        _confirmed(_line("XX-01")).picking_list(Catalog())


def test_order_remembers_its_invoices_and_their_total():
    order = _confirmed(_line("A", quantity=4, price="10.00"))
    order.ship("A", 1, DAY)
    first = order.invoice_shipped(DAY)
    order.ship("A", 3, DAY)
    second = order.invoice_shipped(DAY)

    assert order.invoices == (first, second)
    assert order.invoiced_total == Decimal("40.00")


def test_invoice_carries_the_purchase_order():
    order = _confirmed(_line(), purchase_order="PO-9")
    order.ship("CH-01", 3, DAY)

    assert order.invoice_shipped(DAY).purchase_order == "PO-9"


# Shipping charges


def test_shipping_rates_pick_the_band_of_the_parcel_weight():
    rates = DEFAULT_SHIPPING_RATES

    assert rates.charge(300, Decimal("10.00"), "DE") == Decimal("4.90")
    assert rates.charge(500, Decimal("10.00"), "DE") == Decimal("4.90")
    assert rates.charge(501, Decimal("10.00"), "DE") == Decimal("7.90")
    assert rates.charge(30000, Decimal("10.00"), "DE") == Decimal("29.90")


def test_unknown_weight_pays_the_lightest_band():
    assert DEFAULT_SHIPPING_RATES.charge(0, Decimal("10.00"), "DE") == Decimal("4.90")


def test_parcel_above_the_last_band_is_refused():
    with pytest.raises(OrderError, match="above the limit"):
        DEFAULT_SHIPPING_RATES.charge(30001, Decimal("10.00"), "DE")


def test_shipping_is_free_from_the_free_shipping_amount():
    assert DEFAULT_SHIPPING_RATES.charge(300, Decimal("99.99"), "DE") == Decimal("4.90")
    assert DEFAULT_SHIPPING_RATES.charge(300, Decimal("100.00"), "DE") == Decimal("0.00")


def test_parcels_abroad_pay_the_international_surcharge():
    assert DEFAULT_SHIPPING_RATES.charge(300, Decimal("10.00"), "fr") == Decimal("14.90")


def test_no_home_country_means_no_surcharge():
    rates = ShippingRates([(1000, Decimal("5.00"))], international_surcharge=Decimal("9.00"))

    assert rates.charge(10, Decimal("1.00"), "US") == Decimal("5.00")


@pytest.mark.parametrize("bands", [[], [(0, Decimal("1"))], [(10, Decimal("1")), (10, Decimal("2"))], [(10, Decimal("-1"))]])
def test_bad_bands_are_rejected(bands):
    with pytest.raises(ValueError):
        ShippingRates(bands)


def test_invoice_of_shipped_goods_has_a_shipping_line():
    order = _confirmed(_line("A", quantity=2, price="10.00", weight=100), shipping_rates=DEFAULT_SHIPPING_RATES)
    order.ship("A", 2, DAY)

    invoice = order.invoice_shipped(DAY)

    assert [(line.description, line.unit_price) for line in invoice.line_items] == [
        ("Item A", Decimal("10.00")),
        ("Shipping", Decimal("4.90")),
    ]
    assert invoice.total == Decimal("24.90")


def test_shipping_follows_the_weight_of_the_billed_goods_only():
    order = _confirmed(_line("A", quantity=4, price="10.00", weight=300), shipping_rates=DEFAULT_SHIPPING_RATES)
    order.ship("A", 1, DAY)

    invoice = order.invoice_shipped(DAY)

    assert invoice.line_items[-1].unit_price == Decimal("4.90")


def test_big_orders_ship_free():
    order = _confirmed(_line("A", quantity=1, price="150.00", weight=100), shipping_rates=ShippingRates([(500, Decimal("4.90"))], free_from=Decimal("100.00")))
    order.ship("A", 1, DAY)

    assert [line.description for line in order.invoice_shipped(DAY).line_items] == ["Item A"]


def test_orders_without_shipping_rates_bill_no_shipping():
    order = _confirmed(_line("A", quantity=1, weight=100))
    order.ship("A", 1, DAY)

    assert len(order.invoice_shipped(DAY).line_items) == 1


def test_too_heavy_goods_cannot_be_invoiced_in_one_piece():
    order = _confirmed(_line("A", quantity=1, price="1.00", weight=40000), shipping_rates=DEFAULT_SHIPPING_RATES)
    order.ship("A", 1, DAY)

    with pytest.raises(OrderError):
        order.invoice_shipped(DAY)
