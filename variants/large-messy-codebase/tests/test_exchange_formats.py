from datetime import date
from decimal import Decimal

import pytest

from conftest import make_customer
from invoicing import (
    Address,
    Coupon,
    Customer,
    CustomerTier,
    DEFAULT_TAX_TABLE,
    LineItem,
    Order,
    OrderStatus,
    PaymentTerms,
    Reminder,
    TaxRates,
    TaxTable,
    UnknownJurisdictionError,
    render_order_history,
    render_reminder_letters,
    tier_terms,
)

DAY = date(2026, 3, 2)


def test_tax_table_rows_round_trip():
    table = TaxTable({"DE": TaxRates(Decimal("0.19"), Decimal("0.07")), "US-CA": TaxRates(Decimal("0.0725"), Decimal("0")), "FR": TaxRates(Decimal("0.20"), Decimal("0.055"))})

    rows = table.to_rows()
    copy = TaxTable.from_rows(rows, home_country="DE")

    assert rows == [
        {"jurisdiction": "DE", "standard": "19", "reduced": "7"},
        {"jurisdiction": "FR", "standard": "20", "reduced": "5.5"},
        {"jurisdiction": "US-CA", "standard": "7.25", "reduced": "0"},
    ]
    assert copy.differences_to(table) == {} and copy.home_country == "DE"
    assert TaxTable.from_rows(DEFAULT_TAX_TABLE.to_rows()).differences_to(DEFAULT_TAX_TABLE) == {}


@pytest.mark.parametrize(
    "rows, message",
    [
        ([{"jurisdiction": "DE", "standard": "19"}], "row 1 is missing reduced"),
        ([{"jurisdiction": "DE", "standard": "19", "reduced": "7"}, {"jurisdiction": "de", "standard": "1", "reduced": "1"}], "row 2 lists DE again"),
        ([{"jurisdiction": "DE", "standard": "nineteen", "reduced": "7"}], "row 1: not an amount"),
        ([{"jurisdiction": "DE", "standard": "190", "reduced": "7"}], "row 1:"),
    ],
)
def test_bad_tax_rows_are_rejected(rows, message):
    with pytest.raises(ValueError, match=message):
        TaxTable.from_rows(rows)


def test_tier_terms_are_agreed_terms_with_the_days_of_the_tier():
    assert [tier_terms(tier).net_days for tier in CustomerTier] == [30, 45, 60]
    assert not tier_terms(CustomerTier.GOLD).has_early_discount


def test_order_dict_round_trip_makes_a_draft_with_lines_and_coupon():
    order = Order(make_customer(tier=CustomerTier.GOLD), order_date=DAY, number="ORD-1", purchase_order="PO-1", notes="Hi")
    order.add(LineItem("Chair", Decimal("100.00"), 2, sku="CH-01", weight_grams=500))
    order.apply_coupon(Coupon("TEN", percent_off=Decimal("10")))
    order.confirm()

    copy = Order.from_dict(order.to_dict())

    assert order.to_dict()["status"] == "confirmed" and copy.status is OrderStatus.DRAFT
    assert (copy.number, copy.order_date, copy.purchase_order, copy.notes) == ("ORD-1", DAY, "PO-1", "Hi")
    assert copy.line_items == order.line_items and copy.customer == order.customer and copy.total == order.total


def test_bad_order_dict_is_rejected():
    with pytest.raises(ValueError):
        Order.from_dict({"lines": []})


def test_customer_json_round_trip():
    customer = Customer("C-1", "Acme", Address("DE", "by", "Hauptstr. 1", "Munich", "80331"), CustomerTier.GOLD, True, Decimal("2500.00"), "a@acme.example", "DE123456789")

    assert Customer.from_json(customer.to_json()) == customer
    for text in ("", "[]"):
        with pytest.raises(ValueError):
            Customer.from_json(text)


def test_order_history_text():
    order = Order(make_customer(tax_exempt=True), order_date=DAY, number="ORD-1")
    order.add(LineItem("Chair", Decimal("10.00"), 2, sku="CH-01"))
    order.confirm(on=date(2026, 3, 4))
    order.ship("CH-01", 2, date(2026, 3, 10))

    text = render_order_history(order, date(2026, 3, 20))

    assert text.splitlines()[0] == "History of order ORD-1"
    assert [line.split() for line in text.splitlines()[-3:]] == [["draft", "2026-03-02", "2"], ["confirmed", "2026-03-04", "6"], ["shipped", "2026-03-10", "10"]]


def test_reminder_letters_are_joined_by_page():
    reminders = [Reminder("INV-1", "C-1", 1, 3, Decimal("10.00"), Decimal("0.00")), Reminder("INV-2", "C-2", 2, 20, Decimal("20.00"), Decimal("5.00"))]

    text = render_reminder_letters(reminders, DAY)

    assert text.count("\f") == 1 and "INV-1" in text.split("\f")[0] and "INV-2" in text.split("\f")[1]
    assert render_reminder_letters([], DAY) == ""
