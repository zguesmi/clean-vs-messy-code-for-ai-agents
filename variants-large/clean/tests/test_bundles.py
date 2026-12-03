from decimal import Decimal

import pytest

from invoicing import (
    Bundle,
    Catalog,
    DuplicateProductError,
    Invoice,
    Product,
    TaxCategory,
    UnknownProductError,
)


def _desk_set(notebook, pen) -> Bundle:
    return Bundle("DESK-SET", "Desk set", [(notebook, 2), (pen, 5)], Decimal("10.00"))


def test_bundle_keeps_its_fields(notebook, pen):
    bundle = _desk_set(notebook, pen)

    assert bundle.sku == "DESK-SET"
    assert bundle.name == "Desk set"
    assert bundle.unit_price == Decimal("10.00")
    assert tuple(bundle.components) == ((notebook, 2), (pen, 5))


def test_bundle_sku_is_stored_in_upper_case(notebook):
    assert Bundle(" desk ", "Desk", [(notebook, 1)], Decimal("1")).sku == "DESK"


def test_bundle_components_price_adds_the_component_prices(notebook, pen):
    # 2 x 2.50 + 5 x 1.20
    assert _desk_set(notebook, pen).components_price == Decimal("11.00")


def test_bundle_savings_is_the_gap_to_the_components_price(notebook, pen):
    assert _desk_set(notebook, pen).savings == Decimal("1.00")


def test_bundle_savings_is_zero_when_the_bundle_costs_more(notebook):
    bundle = Bundle("DEAR", "Dear", [(notebook, 1)], Decimal("9.99"))

    assert bundle.savings == Decimal("0")


def test_bundle_lists_the_skus_of_its_components(notebook, pen):
    assert _desk_set(notebook, pen).component_skus == ("NB-01", "PN-01")


def test_bundle_needs_a_component(notebook):
    with pytest.raises(ValueError):
        Bundle("EMPTY", "Empty", [], Decimal("1"))


def test_bundle_rejects_a_zero_quantity(notebook):
    with pytest.raises(ValueError):
        Bundle("B", "Bundle", [(notebook, 0)], Decimal("1"))


def test_bundle_rejects_a_fractional_quantity(notebook):
    with pytest.raises(TypeError):
        Bundle("B", "Bundle", [(notebook, 1.5)], Decimal("1"))


def test_bundle_rejects_a_component_listed_twice(notebook):
    with pytest.raises(ValueError):
        Bundle("B", "Bundle", [(notebook, 1), (notebook, 2)], Decimal("1"))


def test_bundle_rejects_a_negative_price(notebook):
    with pytest.raises(ValueError):
        Bundle("B", "Bundle", [(notebook, 1)], Decimal("-1"))


def test_bundle_rejects_a_float_price(notebook):
    with pytest.raises(TypeError):
        Bundle("B", "Bundle", [(notebook, 1)], 1.5)


def test_catalog_add_bundle_makes_it_a_product(catalog, notebook, pen):
    catalog.add_bundle(_desk_set(notebook, pen))

    product = catalog.get("desk-set")
    assert product.sku == "DESK-SET"
    assert product.unit_price == Decimal("10.00")
    assert "DESK-SET" in catalog


def test_catalog_returns_the_bundle_itself(catalog, notebook, pen):
    bundle = _desk_set(notebook, pen)
    catalog.add_bundle(bundle)

    assert catalog.bundle("desk-set") == bundle
    assert catalog.bundles == (bundle,)


def test_catalog_add_bundle_counts_as_one_product(catalog, notebook, pen):
    before = len(catalog)

    catalog.add_bundle(_desk_set(notebook, pen))

    assert len(catalog) == before + 1


def test_catalog_add_bundle_rejects_an_unknown_component(notebook):
    catalog = Catalog([notebook])
    ghost = Product("GH-01", "Ghost", Decimal("1"))

    with pytest.raises(UnknownProductError):
        catalog.add_bundle(Bundle("B", "Bundle", [(notebook, 1), (ghost, 1)], Decimal("3")))
    assert "B" not in catalog


def test_catalog_add_bundle_rejects_a_taken_sku(catalog, notebook):
    with pytest.raises(DuplicateProductError):
        catalog.add_bundle(Bundle("NB-01", "Clash", [(notebook, 1)], Decimal("1")))


def test_catalog_bundle_lookup_fails_for_a_plain_product(catalog):
    with pytest.raises(UnknownProductError):
        catalog.bundle("NB-01")


def test_bundle_product_uses_the_tax_category_its_components_share(book):
    other_book = Product("BK-02", "Other book", Decimal("5.00"), TaxCategory.REDUCED)
    catalog = Catalog([book, other_book])

    catalog.add_bundle(Bundle("BOOKS", "Books", [(book, 1), (other_book, 1)], Decimal("22.00")))

    assert catalog.get("BOOKS").tax_category is TaxCategory.REDUCED


def test_bundle_product_is_standard_taxed_when_components_differ(book, notebook):
    catalog = Catalog([book, notebook])

    catalog.add_bundle(Bundle("MIX", "Mix", [(book, 1), (notebook, 1)], Decimal("20.00")))

    assert catalog.get("MIX").tax_category is TaxCategory.STANDARD


def test_bundle_goes_on_an_invoice_as_one_line(catalog, notebook, pen):
    catalog.add_bundle(_desk_set(notebook, pen))
    invoice = Invoice()

    line = invoice.add_product(catalog.get("DESK-SET"), 3)

    assert line.sku == "DESK-SET"
    assert invoice.total == Decimal("30.00")
