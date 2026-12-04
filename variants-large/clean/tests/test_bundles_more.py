from decimal import Decimal

import pytest

from invoicing import Bundle, Product

NOTEBOOK = Product("NB-01", "Notebook", Decimal("2.50"))
PEN = Product("PN-01", "Pen", Decimal("1.20"))
BOOK = Product("BK-01", "Book", Decimal("20.00"))


def _set(price="5.00"):
    return Bundle("SET-1", "Desk set", [(NOTEBOOK, 2), (PEN, 1)], Decimal(price))


def test_discount_percent_is_the_saving_over_the_components_price():
    # The components cost 6.20. The bundle costs 5.00. The saving is 1.20, which is 19.35 percent.
    assert _set().discount_percent == Decimal("19.35")


def test_discount_percent_is_zero_without_a_saving():
    assert _set("7.00").discount_percent == Decimal("0.00")


def test_expand_gives_the_component_units_of_one_bundle():
    assert _set().expand() == {"NB-01": 2, "PN-01": 1}


def test_expand_multiplies_by_the_number_of_bundles():
    assert _set().expand(4) == {"NB-01": 8, "PN-01": 4}


def test_allocation_shares_the_bundle_price_by_component_list_price():
    # Weights are 5.00 for the notebooks and 1.20 for the pen. 5.00 of bundle price splits 4.03 and 0.97.
    allocation = _set().component_allocation()

    assert allocation == {"NB-01": Decimal("4.03"), "PN-01": Decimal("0.97")}


def test_allocation_adds_up_to_the_bundle_price():
    bundle = Bundle("SET-2", "Study set", [(NOTEBOOK, 3), (PEN, 2), (BOOK, 1)], Decimal("29.99"))

    assert sum(bundle.component_allocation().values()) == Decimal("29.99")


def test_allocation_of_free_components_follows_the_quantities():
    free_a = Product("FR-A", "Sample A", Decimal("0"))
    free_b = Product("FR-B", "Sample B", Decimal("0"))
    bundle = Bundle("FR-SET", "Samples", [(free_a, 1), (free_b, 3)], Decimal("4.00"))

    assert bundle.component_allocation() == {"FR-A": Decimal("1.00"), "FR-B": Decimal("3.00")}
