from decimal import Decimal

import pytest

from invoicing import Invoice, PriceList, Product, TaxCategory

NOTEBOOK = Product("NB-01", "Notebook", unit_price=Decimal("2.50"))
PEN = Product("PEN-01", "Pen", unit_price=Decimal("1.20"))


def test_price_list_gives_the_contract_price_for_listed_products():
    prices = PriceList({"nb-01": Decimal("2.00")})

    assert prices.price_for(NOTEBOOK) == Decimal("2.00")


def test_price_list_falls_back_to_list_price_for_other_products():
    prices = PriceList({"NB-01": Decimal("2.00")})

    assert prices.price_for(PEN) == Decimal("1.20")


def test_contract_price_above_list_price_is_ignored():
    prices = PriceList({"NB-01": Decimal("3.00")})

    assert prices.price_for(NOTEBOOK) == Decimal("2.50")


def test_empty_price_list_uses_list_prices():
    assert PriceList().price_for(NOTEBOOK) == Decimal("2.50")


def test_price_list_rejects_negative_prices():
    with pytest.raises(ValueError):
        PriceList({"NB-01": Decimal("-0.01")})


def test_price_list_rejects_two_prices_for_the_same_sku():
    with pytest.raises(ValueError):
        PriceList({"nb-01": Decimal("2.00"), "NB-01": Decimal("2.10")})


def test_price_list_rejects_float_prices():
    with pytest.raises(TypeError):
        PriceList({"NB-01": 2.0})


def test_invoice_adds_product_at_contract_price():
    invoice = Invoice()

    line = invoice.add_product(NOTEBOOK, quantity=3, price_list=PriceList({"NB-01": Decimal("2.00")}))

    assert line.unit_price == Decimal("2.00")
    assert line.sku == "NB-01"
    assert invoice.total == Decimal("6.00")


def test_contract_price_keeps_the_product_tax_category():
    book = Product("BK-01", "Field guide", unit_price=Decimal("12.00"), tax_category=TaxCategory.REDUCED)
    invoice = Invoice()

    line = invoice.add_product(book, quantity=1, price_list=PriceList({"BK-01": Decimal("10.00")}))

    assert line.tax_category is TaxCategory.REDUCED
