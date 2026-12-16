from decimal import Decimal

import pytest

from invoicing import Catalog, DuplicateProductError, Invoice, PriceList, Product, UnknownProductError

NOTEBOOK = Product("NB-01", "Notebook", unit_price=Decimal("2.50"))


@pytest.mark.parametrize("code", ["nb01", "NB 01", "nb - 01", " N-B-0-1 "])
def test_catalog_finds_a_product_whatever_way_its_code_is_typed(code):
    catalog = Catalog([NOTEBOOK])

    assert catalog.get(code) == NOTEBOOK
    assert code in catalog


def test_catalog_still_tells_different_codes_apart():
    catalog = Catalog([NOTEBOOK])

    assert "NB-02" not in catalog
    with pytest.raises(UnknownProductError):
        catalog.get("nb02")


def test_codes_that_differ_only_in_case_spaces_or_dashes_are_the_same_product():
    catalog = Catalog([NOTEBOOK])

    with pytest.raises(DuplicateProductError):
        catalog.add(Product("NB01", "Other notebook", unit_price=Decimal("3.00")))


def test_product_code_is_stored_as_entered():
    assert Catalog([NOTEBOOK]).get("nb01").sku == "NB-01"


@pytest.mark.parametrize("code", ["nb01", "NB 01"])
def test_price_list_matches_a_product_whatever_way_its_code_is_typed(code):
    prices = PriceList({code: Decimal("2.00")})

    assert prices.price_for(NOTEBOOK) == Decimal("2.00")


def test_invoice_uses_the_contract_price_for_a_code_typed_differently():
    invoice = Invoice()

    line = invoice.add_product(NOTEBOOK, quantity=3, price_list=PriceList({"nb01": Decimal("2.00")}))

    assert line.unit_price == Decimal("2.00")
    assert invoice.total == Decimal("6.00")


def test_price_list_rejects_two_prices_for_codes_that_mean_the_same_product():
    with pytest.raises(ValueError):
        PriceList({"NB-01": Decimal("2.00"), "nb 01": Decimal("2.10")})
