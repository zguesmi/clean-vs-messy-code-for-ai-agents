from datetime import date
from decimal import Decimal

import pytest

from conftest import make_customer
from invoicing import (
    Coupon,
    LineItem,
    Order,
    OrderError,
    OrderStatus,
    Product,
    can_change,
    next_statuses,
    split_into_parcels,
)

DAY = date(2026, 3, 2)
CUSTOMER = make_customer(tax_exempt=True)


def _order(*lines, **options):
    order = Order(CUSTOMER, order_date=DAY, **options)
    for line in lines or [LineItem("Chair", Decimal("10.00"), 5, sku="CH-01", weight_grams=300)]:
        order.add(line)
    return order


# Status


def test_status_descriptions_and_flags():
    assert OrderStatus.DRAFT.accepts_edits and not OrderStatus.CONFIRMED.accepts_edits
    assert OrderStatus.CONFIRMED.accepts_shipments and OrderStatus.PARTLY_SHIPPED.accepts_shipments
    assert not OrderStatus.SHIPPED.accepts_shipments
    assert OrderStatus.SHIPPED.is_final and OrderStatus.CANCELLED.is_final and not OrderStatus.DRAFT.is_final
    assert all(status.description for status in OrderStatus)


def test_next_statuses_follow_the_allowed_changes():
    assert next_statuses(OrderStatus.DRAFT) == (OrderStatus.CONFIRMED, OrderStatus.CANCELLED)
    assert next_statuses(OrderStatus.SHIPPED) == ()
    assert can_change(OrderStatus.PARTLY_SHIPPED, OrderStatus.SHIPPED)
    assert not can_change(OrderStatus.SHIPPED, OrderStatus.CANCELLED)


def test_history_records_each_status_with_its_day():
    order = _order()
    order.confirm(on=date(2026, 3, 3))
    order.ship("CH-01", 2, date(2026, 3, 5))
    order.ship("CH-01", 1, date(2026, 3, 6))
    order.ship("CH-01", 2, date(2026, 3, 9))

    assert [(change.status, change.changed_on) for change in order.history] == [
        (OrderStatus.DRAFT, DAY),
        (OrderStatus.CONFIRMED, date(2026, 3, 3)),
        (OrderStatus.PARTLY_SHIPPED, date(2026, 3, 5)),
        (OrderStatus.SHIPPED, date(2026, 3, 9)),
    ]


def test_history_dates_default_to_the_order_date():
    order = _order()
    order.confirm()
    order.cancel("Changed mind")

    assert [change.changed_on for change in order.history] == [DAY, DAY, DAY]


def test_days_in_status_count_up_to_today_for_the_current_status():
    order = _order()
    order.confirm(on=date(2026, 3, 3))
    order.ship("CH-01", 5, date(2026, 3, 8))

    assert order.days_in_status(OrderStatus.DRAFT, date(2026, 3, 20)) == 1
    assert order.days_in_status(OrderStatus.CONFIRMED, date(2026, 3, 20)) == 5
    assert order.days_in_status(OrderStatus.SHIPPED, date(2026, 3, 20)) == 12
    assert order.days_in_status(OrderStatus.CANCELLED, date(2026, 3, 20)) == 0


def test_close_backorder_enters_shipped_on_the_last_shipping_day():
    order = _order()
    order.confirm()
    order.ship("CH-01", 2, date(2026, 3, 5))
    order.close_backorder()

    assert order.history[-1].status is OrderStatus.SHIPPED
    assert order.history[-1].changed_on == date(2026, 3, 5)


# Problems


def test_a_good_order_has_no_problems():
    assert _order().problems() == ()


def test_problems_list_everything_in_one_go_with_errors_first():
    order = _order(LineItem("Gift", Decimal("0.00"), 1, sku="GF-01"), LineItem("Plain", Decimal("5.00"), 1), LineItem("Gift", Decimal("0.00"), 1, sku="GF-01"))

    problems = order.problems()

    assert [(problem.severity, problem.code) for problem in problems] == [
        ("error", "no_sku"),
        ("warning", "free_line"),
        ("warning", "split_sku"),
        ("warning", "free_line"),
    ]


def test_an_empty_order_has_the_no_lines_error():
    assert [problem.code for problem in Order(CUSTOMER, order_date=DAY).problems()] == ["no_lines"]


def test_problems_include_the_credit_limit_as_error_or_warning():
    near = _order(LineItem("Desk", Decimal("850.00"), 1, sku="DK-01"))
    over = _order(LineItem("Desk", Decimal("1500.00"), 1, sku="DK-01"))

    assert [(p.severity, p.code) for p in near.problems()] == [("warning", "credit_warning")]
    assert [(p.severity, p.code) for p in over.problems()] == [("error", "credit_limit")]
    assert [(p.severity, p.code) for p in near.problems(outstanding=Decimal("200.00"))] == [("error", "credit_limit")]


def test_problems_include_quantity_rules():
    order = Order(CUSTOMER, order_date=DAY)
    order.add_product(Product("BX-06", "Box", Decimal("6.00"), order_multiple=6), 7)

    assert [p.code for p in order.problems()] == ["quantity_rule"]


# Parcels


def test_parcels_pack_the_backorder_by_weight():
    order = _order(LineItem("Chair", Decimal("10.00"), 5, sku="CH-01", weight_grams=300))
    order.confirm()

    parcels = order.parcels(max_grams=1000)

    assert [(parcel.items, parcel.weight_grams) for parcel in parcels] == [((("CH-01", 3),), 900), ((("CH-01", 2),), 600)]


def test_parcels_only_hold_goods_that_still_wait_to_ship():
    order = _order()
    order.confirm()
    order.ship("CH-01", 4, DAY)

    (parcel,) = order.parcels()

    assert parcel.units == 1


def test_parcels_put_light_units_in_the_gaps_of_heavy_ones():
    parcels = split_into_parcels({"HEAVY": 2, "LIGHT": 4}, {"HEAVY": 600, "LIGHT": 200}, 1000)

    assert [(p.items, p.weight_grams) for p in parcels] == [
        ((("HEAVY", 1), ("LIGHT", 2)), 1000),
        ((("HEAVY", 1), ("LIGHT", 2)), 1000),
    ]


def test_units_of_unknown_weight_fit_anywhere():
    (parcel,) = split_into_parcels({"A": 3}, {}, 1000)

    assert (parcel.weight_grams, parcel.units) == (0, 3)


def test_a_unit_above_the_parcel_limit_is_an_error():
    with pytest.raises(OrderError, match="above the parcel limit"):
        split_into_parcels({"A": 1}, {"A": 1500}, 1000)


def test_no_goods_make_no_parcels():
    assert split_into_parcels({}, {}, 1000) == ()


# Proforma and repeat orders


def test_proforma_invoice_holds_the_whole_order_and_changes_nothing():
    order = _order(number="ORD-1", purchase_order="PO-9")
    order.apply_coupon(Coupon("TEN", percent_off=Decimal("10")))

    invoice = order.proforma_invoice(date(2026, 3, 10))

    assert invoice.number == "PRO-ORD-1"
    assert invoice.total == Decimal("45.00")
    assert invoice.purchase_order == "PO-9"
    assert order.status is OrderStatus.DRAFT and order.invoices == ()


def test_proforma_invoice_of_an_order_without_a_number():
    assert _order().proforma_invoice(DAY).number == "PRO"


def test_copy_as_draft_repeats_the_order():
    order = _order(number="ORD-1", purchase_order="PO-9", notes="Leave at the door")
    order.apply_coupon(Coupon("TEN", percent_off=Decimal("10"), expires_on=date(2026, 6, 30)))
    order.confirm()
    order.ship("CH-01", 5, DAY)

    repeat = order.copy_as_draft(date(2026, 4, 1), "ORD-2")

    assert repeat.status is OrderStatus.DRAFT
    assert (repeat.number, repeat.order_date, repeat.purchase_order, repeat.notes) == ("ORD-2", date(2026, 4, 1), "PO-9", "Leave at the door")
    assert repeat.line_items == order.line_items
    assert repeat.coupon is order.coupon
    assert repeat.shipments == ()


def test_copy_drops_a_coupon_that_is_no_longer_valid():
    order = _order()
    order.apply_coupon(Coupon("TEN", percent_off=Decimal("10"), expires_on=date(2026, 3, 31)))

    assert order.copy_as_draft(date(2026, 4, 1)).coupon is None


def test_copy_keeps_the_quantity_rules_of_catalog_products():
    order = Order(CUSTOMER, order_date=DAY)
    order.add_product(Product("BX-06", "Box", Decimal("6.00"), order_multiple=6), 12)

    repeat = order.copy_as_draft(DAY)

    repeat.update_quantity("BX-06", 7)
    assert [p.code for p in repeat.problems()] == ["quantity_rule"]
