from datetime import date
from decimal import Decimal

import pytest

from conftest import make_customer
from invoicing import (
    Catalog,
    Plan,
    Product,
    Subscription,
    UnknownProductError,
    ean13_check_digit,
    is_valid_ean13,
    render_renewal_notice,
)
from ledger_helpers import ledger_with, make_invoice

BOOK = "9780306406157"


@pytest.mark.parametrize("first_twelve, digit", [("978030640615", 7), ("400638133393", 1), ("590123412345", 7), ("000000000000", 0)])
def test_ean13_check_digit(first_twelve, digit):
    assert ean13_check_digit(first_twelve) == digit


@pytest.mark.parametrize("text", ["97803064061", "97803064061570", "978030640615A", ""])
def test_check_digit_needs_twelve_digits_or_a_full_code_of_digits(text):
    if len(text) == 12 or not text:
        with pytest.raises(ValueError):
            ean13_check_digit(text)
    assert not is_valid_ean13(text)


def test_valid_and_invalid_ean13_codes():
    assert is_valid_ean13(BOOK) and is_valid_ean13("978 0306 40615 7") and is_valid_ean13("4006381333931")
    assert not is_valid_ean13("9780306406158") and not is_valid_ean13("9780306406150")


def test_product_checks_and_stores_its_barcode():
    product = Product("BK-01", "Book", Decimal("20.00"), barcode="978 0306 40615 7")

    assert product.barcode == BOOK
    assert Product("BK-02", "Other", Decimal("1.00")).barcode == ""
    with pytest.raises(ValueError, match="EAN-13"):
        Product("BK-03", "Bad", Decimal("1.00"), barcode="9780306406158")


def test_catalog_finds_products_by_barcode():
    catalog = Catalog([Product("BK-01", "Book", Decimal("20.00"), barcode=BOOK), Product("PN-01", "Pen", Decimal("1.20"))])

    assert catalog.by_barcode(" 978 0306 40615 7 ").sku == "BK-01"
    for text in ("4006381333931", ""):
        with pytest.raises(UnknownProductError):
            catalog.by_barcode(text)


def test_barcodes_survive_the_catalog_rows_round_trip():
    catalog = Catalog([Product("BK-01", "Book", Decimal("20.00"), barcode=BOOK)])

    assert Catalog.from_rows(catalog.export_rows()).catalog.get("BK-01").barcode == BOOK
    assert Catalog.from_rows([{"sku": "X-1", "name": "X", "unit_price": "1", "barcode": "123"}]).errors[0].message.startswith("not a valid EAN-13")


def test_long_statement_references_keep_both_ends():
    from invoicing import Payment, customer_statement, render_statement

    ledger = ledger_with(make_invoice("INV-2026-000123456789", "10.00"))
    ledger.record_payment(Payment("C-1", Decimal("5.00"), date(2026, 3, 20), reference="BANK-TRANSFER-REFERENCE-77"))

    text = render_statement(customer_statement(ledger, "C-1", date(2026, 3, 1), date(2026, 3, 31)))

    assert "INV-2...56789" in text and "BANK-...CE-77" in text
    assert "INV-2026...23456789 due 2026-04-01" in text


def test_renewal_notice_shows_price_discounts_and_tax():
    from invoicing import Coupon

    subscription = Subscription(make_customer(), Plan("PRO", "Pro", Decimal("100.00")), date(2026, 1, 1))
    subscription.apply_coupon(Coupon("TEN", percent_off=Decimal("10")), date(2026, 1, 1))

    text = render_renewal_notice(subscription, date(2026, 2, 1))

    assert text.splitlines()[0] == "Your Pro subscription renews on 2026-02-01."
    assert [line.split() for line in text.splitlines()[1:]] == [
        ["Price", "before", "tax", "100.00"],
        ["Discounts", "-10.00"],
        ["Tax", "17.10"],
        ["Total", "107.10"],
    ]


def test_renewal_notice_without_tax_or_discount_has_only_price_and_total():
    subscription = Subscription(make_customer(tax_exempt=True), Plan("PRO", "Pro", Decimal("100.00")), date(2026, 1, 1))

    assert len(render_renewal_notice(subscription, date(2026, 2, 1)).splitlines()) == 3
