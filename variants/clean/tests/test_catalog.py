from decimal import Decimal

import pytest

from invoicing import Catalog, DuplicateProductError, Product, TaxCategory, UnknownProductError


def _notebook() -> Product:
    return Product("NB-01", "Notebook", unit_price=Decimal("2.50"))


def test_product_defaults_to_standard_tax_category():
    assert _notebook().tax_category is TaxCategory.STANDARD


def test_product_sku_is_stored_in_upper_case():
    assert Product(" nb-01 ", "Notebook", unit_price=Decimal("2.50")).sku == "NB-01"


@pytest.mark.parametrize(
    "sku, name, unit_price",
    [("", "Notebook", Decimal("1")), ("NB-01", "", Decimal("1")), ("NB-01", "Notebook", Decimal("-1"))],
)
def test_product_rejects_invalid_fields(sku, name, unit_price):
    with pytest.raises(ValueError):
        Product(sku, name, unit_price=unit_price)


def test_product_rejects_float_price():
    with pytest.raises(TypeError):
        Product("NB-01", "Notebook", unit_price=2.5)


def test_catalog_returns_product_by_sku_in_any_case():
    catalog = Catalog([_notebook()])

    assert catalog.get("nb-01") == _notebook()


def test_catalog_raises_for_unknown_sku():
    with pytest.raises(UnknownProductError):
        Catalog().get("NB-01")


def test_catalog_rejects_duplicate_sku():
    catalog = Catalog([_notebook()])

    with pytest.raises(DuplicateProductError):
        catalog.add(Product("NB-01", "Other notebook", unit_price=Decimal("3.00")))


def test_catalog_lists_products_in_order_added_and_supports_membership():
    pen = Product("PEN-01", "Pen", unit_price=Decimal("1.20"))
    catalog = Catalog()
    catalog.add(_notebook())
    catalog.add(pen)

    assert catalog.products == (_notebook(), pen)
    assert len(catalog) == 2
    assert "pen-01" in catalog
    assert "ERASER" not in catalog
