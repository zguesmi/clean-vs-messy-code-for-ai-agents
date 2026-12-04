from decimal import Decimal

import pytest

from invoicing import Bundle, PriceList, Product, TaxCategory

NOTEBOOK = Product("NB-01", "Notebook", Decimal("2.50"), cost_price=Decimal("1.00"))
PEN = Product("PN-01", "Pen", Decimal("1.20"), cost_price=Decimal("0.30"))
MARKER = Product("MK-01", "Marker", Decimal("1.50"))


def _bundle(price="5.00"):
    return Bundle("SET-1", "Desk set", [(NOTEBOOK, 2), (PEN, 1)], Decimal(price))


def test_bundle_knows_its_components():
    bundle = _bundle()

    assert bundle.contains("nb-01") and not bundle.contains("MK-01")
    assert (bundle.quantity_of("NB-01"), bundle.quantity_of("XX")) == (2, 0)


def test_substitute_swaps_one_component_and_keeps_the_price():
    swapped = _bundle().substitute("pn-01", MARKER)

    assert swapped.component_skus == ("NB-01", "MK-01")
    assert swapped.quantity_of("MK-01") == 1 and swapped.unit_price == Decimal("5.00")


def test_substitute_errors():
    with pytest.raises(ValueError, match="not a component"):
        _bundle().substitute("XX-01", MARKER)
    with pytest.raises(ValueError, match="already"):
        _bundle().substitute("PN-01", NOTEBOOK)


def test_scaled_bundle_doubles_units_and_price():
    double = _bundle().scaled(2, "SET-2", "Double desk set")

    assert (double.sku, double.unit_price, double.quantity_of("NB-01")) == ("SET-2", Decimal("10.00"), 4)
    with pytest.raises(ValueError):
        _bundle().scaled(1, "SET-2", "x")


def test_pricing_warnings():
    assert _bundle().pricing_warnings() == ()
    assert "costs more than its components" in _bundle("9.00").pricing_warnings()[0]
    assert "below the cost" in _bundle("2.00").pricing_warnings()[0]


def test_product_labels_and_rules():
    assert NOTEBOOK.label() == "NB-01 Notebook 2.50"
    assert NOTEBOOK.discontinued().label() == "NB-01 Notebook 2.50 (discontinued)"
    assert NOTEBOOK.with_weight(120).weight_grams == 120
    boxed = NOTEBOOK.with_order_rules(4, 2)
    assert (boxed.min_order_quantity, boxed.order_multiple) == (4, 2)
    assert boxed.allowed_quantities(10) == (4, 6, 8, 10)


def test_price_list_rows_round_trip():
    prices = PriceList({"pn-01": Decimal("1.00"), "NB-01": Decimal("2.40")}, breaks={"NB-01": [(5, Decimal("2.20")), (8, Decimal("2.00"))]})

    rows = prices.to_rows()
    copy = PriceList.from_rows(rows)

    assert rows[0] == {"sku": "NB-01", "price": "2.40"}
    assert rows[-1] == {"sku": "NB-01", "min_quantity": "8", "price": "2.00"}
    assert copy.to_rows() == rows
    assert copy.price_for(NOTEBOOK, quantity=8) == Decimal("2.00")


def test_price_list_rows_need_a_sku_and_a_price():
    with pytest.raises(ValueError):
        PriceList.from_rows([{"sku": "NB-01"}])


def test_canadian_and_australian_rates_are_in_the_default_table():
    from invoicing import DEFAULT_TAX_TABLE, Address, jurisdiction_name

    assert DEFAULT_TAX_TABLE.rates_for(Address("CA", "on")).standard == Decimal("0.13")
    assert DEFAULT_TAX_TABLE.rates_for(Address("AU")).standard == Decimal("0.10")
    assert not DEFAULT_TAX_TABLE.covers(Address("CA", "XX"))
    assert jurisdiction_name("CA-QC") == "Quebec, Canada"
