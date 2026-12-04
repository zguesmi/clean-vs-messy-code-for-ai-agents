from datetime import date
from decimal import Decimal

import pytest

from invoicing import (
    Bundle,
    Catalog,
    DuplicateProductError,
    Product,
    TaxCategory,
    UnknownProductError,
)


@pytest.fixture
def catalog():
    return Catalog(
        [
            Product("NB-01", "Notebook A5", Decimal("2.50")),
            Product("NB-02", "Notebook A4", Decimal("3.50")),
            Product("PN-01", "Pen", Decimal("1.20")),
            Product("BK-01", "Book", Decimal("20.00"), TaxCategory.REDUCED),
            Product("STAMP", "Stamp", Decimal("0.50"), TaxCategory.ZERO),
        ]
    )


def test_search_finds_products_by_name_ignoring_case(catalog):
    assert [p.sku for p in catalog.search("note")] == ["NB-01", "NB-02"]


def test_search_finds_products_by_sku(catalog):
    assert [p.sku for p in catalog.search("pn-")] == ["PN-01"]


def test_search_without_a_match_is_empty(catalog):
    assert catalog.search("lamp") == ()


def test_in_category_lists_the_products_of_one_tax_category(catalog):
    assert [p.sku for p in catalog.in_category(TaxCategory.REDUCED)] == ["BK-01"]
    assert [p.sku for p in catalog.in_category(TaxCategory.STANDARD)] == ["NB-01", "NB-02", "PN-01"]


def test_family_lists_products_with_the_same_sku_prefix(catalog):
    assert [p.sku for p in catalog.family("nb")] == ["NB-01", "NB-02"]
    assert [p.sku for p in catalog.family("NB-99")] == ["NB-01", "NB-02"]


def test_a_sku_without_hyphen_is_its_own_family(catalog):
    assert [p.sku for p in catalog.family("stamp")] == ["STAMP"]


def test_remove_takes_a_product_out(catalog):
    catalog.remove("pn-01")

    assert "PN-01" not in catalog
    assert len(catalog) == 4


def test_remove_unknown_product_is_an_error(catalog):
    with pytest.raises(UnknownProductError):
        catalog.remove("XX-01")


def test_a_component_of_a_bundle_cannot_be_removed(catalog):
    catalog.add_bundle(Bundle("SET-1", "Desk set", [(catalog.get("NB-01"), 2), (catalog.get("PN-01"), 1)], Decimal("5.00")))

    with pytest.raises(DuplicateProductError):
        catalog.remove("NB-01")


def test_removing_a_bundle_removes_its_bundle_record_too(catalog):
    catalog.add_bundle(Bundle("SET-1", "Desk set", [(catalog.get("NB-01"), 2)], Decimal("4.00")))

    catalog.remove("SET-1")

    assert catalog.bundles == ()
    catalog.remove("NB-01")


def test_discontinue_keeps_the_product_but_hides_it_from_active_products(catalog):
    catalog.discontinue("PN-01")

    assert catalog.get("PN-01").active is False
    assert "PN-01" in catalog
    assert [p.sku for p in catalog.active_products] == ["NB-01", "NB-02", "BK-01", "STAMP"]


def test_a_scheduled_price_applies_from_its_day(catalog):
    catalog.schedule_price("NB-01", Decimal("2.75"), date(2026, 7, 1))

    assert catalog.get("NB-01", on=date(2026, 6, 30)).unit_price == Decimal("2.50")
    assert catalog.get("NB-01", on=date(2026, 7, 1)).unit_price == Decimal("2.75")


def test_get_without_a_day_returns_the_current_list_price(catalog):
    catalog.schedule_price("NB-01", Decimal("2.75"), date(2026, 7, 1))

    assert catalog.get("NB-01").unit_price == Decimal("2.50")


def test_price_changes_apply_in_day_order_whatever_the_order_added(catalog):
    catalog.schedule_price("NB-01", Decimal("3.00"), date(2027, 1, 1))
    catalog.schedule_price("NB-01", Decimal("2.75"), date(2026, 7, 1))

    assert catalog.get("NB-01", on=date(2026, 12, 31)).unit_price == Decimal("2.75")
    assert catalog.get("NB-01", on=date(2027, 1, 1)).unit_price == Decimal("3.00")
    assert [c.unit_price for c in catalog.price_history("NB-01")] == [Decimal("2.75"), Decimal("3.00")]


def test_a_second_change_for_the_same_day_replaces_the_first(catalog):
    catalog.schedule_price("NB-01", Decimal("2.75"), date(2026, 7, 1))
    catalog.schedule_price("NB-01", Decimal("2.90"), date(2026, 7, 1))

    assert [c.unit_price for c in catalog.price_history("NB-01")] == [Decimal("2.90")]


def test_scheduled_price_is_checked(catalog):
    with pytest.raises(ValueError):
        catalog.schedule_price("NB-01", Decimal("-1"), date(2026, 7, 1))
    with pytest.raises(UnknownProductError):
        catalog.schedule_price("XX-01", Decimal("1"), date(2026, 7, 1))


def test_price_history_of_an_unchanged_product_is_empty(catalog):
    assert catalog.price_history("NB-02") == ()


def test_dated_get_keeps_the_other_fields(catalog):
    catalog.schedule_price("BK-01", Decimal("22.00"), date(2026, 7, 1))

    product = catalog.get("BK-01", on=date(2026, 8, 1))

    assert (product.name, product.tax_category) == ("Book", TaxCategory.REDUCED)
