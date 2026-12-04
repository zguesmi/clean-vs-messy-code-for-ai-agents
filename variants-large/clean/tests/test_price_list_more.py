from datetime import date
from decimal import Decimal

import pytest

from invoicing import PriceList, Product

NOTEBOOK = Product("NB-01", "Notebook", Decimal("2.50"))
PEN = Product("PN-01", "Pen", Decimal("1.20"))


def test_price_list_is_valid_without_dates():
    assert PriceList({}).is_valid_on(date(2026, 3, 2))


def test_price_list_is_valid_from_its_first_to_its_last_day():
    prices = PriceList({}, valid_from=date(2026, 3, 1), valid_until=date(2026, 3, 31))

    assert not prices.is_valid_on(date(2026, 2, 28))
    assert prices.is_valid_on(date(2026, 3, 1))
    assert prices.is_valid_on(date(2026, 3, 31))
    assert not prices.is_valid_on(date(2026, 4, 1))


def test_price_list_cannot_end_before_it_starts():
    with pytest.raises(ValueError):
        PriceList({}, valid_from=date(2026, 3, 2), valid_until=date(2026, 3, 1))


def test_price_outside_the_validity_is_the_list_price():
    prices = PriceList({"NB-01": Decimal("2.00")}, valid_until=date(2026, 3, 31))

    assert prices.price_for(NOTEBOOK, on=date(2026, 3, 31)) == Decimal("2.00")
    assert prices.price_for(NOTEBOOK, on=date(2026, 4, 1)) == Decimal("2.50")


def test_price_without_a_day_ignores_the_validity():
    prices = PriceList({"NB-01": Decimal("2.00")}, valid_until=date(2026, 3, 31))

    assert prices.price_for(NOTEBOOK) == Decimal("2.00")


def test_quantity_break_lowers_the_price_from_its_quantity():
    prices = PriceList({"NB-01": Decimal("2.40")}, breaks={"NB-01": [(5, Decimal("2.20")), (8, Decimal("2.00"))]})

    assert prices.price_for(NOTEBOOK, quantity=1) == Decimal("2.40")
    assert prices.price_for(NOTEBOOK, quantity=4) == Decimal("2.40")
    assert prices.price_for(NOTEBOOK, quantity=5) == Decimal("2.20")
    assert prices.price_for(NOTEBOOK, quantity=7) == Decimal("2.20")
    assert prices.price_for(NOTEBOOK, quantity=8) == Decimal("2.00")


def test_breaks_may_be_given_in_any_order():
    prices = PriceList({}, breaks={"NB-01": [(8, Decimal("2.00")), (5, Decimal("2.20"))]})

    assert prices.price_for(NOTEBOOK, quantity=6) == Decimal("2.20")


def test_a_break_without_a_base_price_leaves_small_quantities_at_list_price():
    prices = PriceList({}, breaks={"NB-01": [(3, Decimal("2.00"))]})

    assert prices.price_for(NOTEBOOK, quantity=2) == Decimal("2.50")
    assert prices.price_for(NOTEBOOK, quantity=3) == Decimal("2.00")


def test_a_break_price_above_the_list_price_is_ignored():
    prices = PriceList({}, breaks={"NB-01": [(3, Decimal("9.00"))]})

    assert prices.price_for(NOTEBOOK, quantity=3) == Decimal("2.50")


@pytest.mark.parametrize("minimum", [0, 1, -3])
def test_a_break_must_start_at_two_units_or_more(minimum):
    with pytest.raises(ValueError):
        PriceList({}, breaks={"NB-01": [(minimum, Decimal("2.00"))]})


def test_two_breaks_at_the_same_quantity_are_an_error():
    with pytest.raises(ValueError):
        PriceList({}, breaks={"NB-01": [(3, Decimal("2.00")), (3, Decimal("1.90"))]})


def test_break_prices_are_checked():
    with pytest.raises(ValueError):
        PriceList({}, breaks={"NB-01": [(3, Decimal("-1"))]})


def test_percent_off_makes_a_contract_price_for_each_product():
    prices = PriceList.percent_off([NOTEBOOK, PEN], Decimal("10"))

    assert prices.price_for(NOTEBOOK) == Decimal("2.25")
    assert prices.price_for(PEN) == Decimal("1.08")
    assert "pn-01" in prices


def test_percent_off_takes_the_validity_dates():
    prices = PriceList.percent_off([NOTEBOOK], Decimal("10"), valid_from=date(2026, 1, 1))

    assert not prices.is_valid_on(date(2025, 12, 31))


@pytest.mark.parametrize("percent", [Decimal("-1"), Decimal("101")])
def test_percent_off_must_be_between_zero_and_one_hundred(percent):
    with pytest.raises(ValueError):
        PriceList.percent_off([NOTEBOOK], percent)


def test_saving_is_the_gap_to_the_list_price():
    prices = PriceList({"NB-01": Decimal("2.00")})

    assert prices.saving_for(NOTEBOOK) == Decimal("0.50")
    assert prices.saving_for(PEN) == Decimal("0.00")
