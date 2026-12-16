from decimal import Decimal

import pytest

from invoicing import LineItem, Product, TaxCategory


def test_line_item_total_is_unit_price_times_quantity():
    item = LineItem("Notebook", unit_price=Decimal("2.50"), quantity=4)

    assert item.total == Decimal("10.00")


def test_line_item_total_is_rounded_to_cents():
    item = LineItem("Screw", unit_price=Decimal("0.125"), quantity=3)

    assert item.total == Decimal("0.38")


def test_line_item_accepts_whole_number_price():
    assert LineItem("Desk", unit_price=200, quantity=1).total == Decimal("200.00")


def test_line_item_defaults_to_standard_tax_category_and_no_sku():
    item = LineItem("Notebook", unit_price=Decimal("2.50"), quantity=1)

    assert item.tax_category is TaxCategory.STANDARD
    assert item.sku == ""


def test_line_item_rejects_zero_quantity():
    with pytest.raises(ValueError):
        LineItem("Notebook", unit_price=Decimal("2.50"), quantity=0)


def test_line_item_rejects_negative_unit_price():
    with pytest.raises(ValueError):
        LineItem("Notebook", unit_price=Decimal("-1.00"), quantity=1)


def test_line_item_rejects_empty_description():
    with pytest.raises(ValueError):
        LineItem("  ", unit_price=Decimal("1.00"), quantity=1)


def test_line_item_rejects_float_price():
    with pytest.raises(TypeError):
        LineItem("Notebook", unit_price=2.5, quantity=1)


def test_line_item_rejects_fractional_quantity():
    with pytest.raises(TypeError):
        LineItem("Notebook", unit_price=Decimal("2.50"), quantity=1.5)


def test_line_item_from_product_copies_price_name_sku_and_tax_category():
    book = Product("BK-01", "Field guide", unit_price=Decimal("12.00"), tax_category=TaxCategory.REDUCED)

    item = LineItem.from_product(book, quantity=2)

    assert item == LineItem(
        "Field guide", unit_price=Decimal("12.00"), quantity=2, tax_category=TaxCategory.REDUCED, sku="BK-01"
    )
    assert item.total == Decimal("24.00")
