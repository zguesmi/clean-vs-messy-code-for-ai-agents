from decimal import Decimal

import pytest

from invoicing import LineItem, Product, TaxCategory


def test_product_defaults_are_a_sellable_single_unit():
    product = Product("NB-01", "Notebook", Decimal("2.50"))

    assert (product.description, product.weight_grams, product.active) == ("", 0, True)
    assert (product.min_order_quantity, product.order_multiple) == (1, 1)


def test_description_is_trimmed():
    assert Product("NB-01", "Notebook", Decimal("2.50"), description="  A5, ruled ").description == "A5, ruled"


@pytest.mark.parametrize("field, value", [("weight_grams", -1), ("min_order_quantity", 0), ("order_multiple", 0)])
def test_limits_below_their_minimum_are_rejected(field, value):
    with pytest.raises(ValueError):
        Product("NB-01", "Notebook", Decimal("2.50"), **{field: value})


@pytest.mark.parametrize("field", ["weight_grams", "min_order_quantity", "order_multiple"])
@pytest.mark.parametrize("value", [1.5, "2", True])
def test_limits_must_be_whole_numbers(field, value):
    with pytest.raises(TypeError):
        Product("NB-01", "Notebook", Decimal("2.50"), **{field: value})


def test_with_price_returns_a_copy_with_the_new_price():
    product = Product("NB-01", "Notebook", Decimal("2.50"), weight_grams=120)

    cheaper = product.with_price(Decimal("2.00"))

    assert cheaper.unit_price == Decimal("2.00")
    assert cheaper.weight_grams == 120
    assert product.unit_price == Decimal("2.50")


def test_with_price_checks_the_price():
    with pytest.raises(ValueError):
        Product("NB-01", "Notebook", Decimal("2.50")).with_price(Decimal("-1"))


def test_discontinued_returns_an_inactive_copy():
    product = Product("NB-01", "Notebook", Decimal("2.50"))

    assert product.discontinued().active is False
    assert product.active is True


def test_line_from_product_takes_the_weight():
    product = Product("NB-01", "Notebook", Decimal("2.50"), weight_grams=120)

    line = LineItem.from_product(product, 3)

    assert line.weight_grams == 120
    assert line.total_weight_grams == 360


def test_line_weight_must_be_a_non_negative_whole_number():
    with pytest.raises(ValueError):
        LineItem("Chair", Decimal("1"), 1, weight_grams=-5)
    with pytest.raises(TypeError):
        LineItem("Chair", Decimal("1"), 1, weight_grams=1.5)


def test_with_quantity_keeps_the_weight():
    line = LineItem("Chair", Decimal("1"), 2, sku="CH-01", weight_grams=500)

    assert line.with_quantity(5).total_weight_grams == 2500


def test_with_unit_price_keeps_everything_else():
    line = LineItem("Chair", Decimal("10.00"), 2, TaxCategory.REDUCED, "CH-01", 500)

    assert line.with_unit_price(Decimal("8.00")) == LineItem("Chair", Decimal("8.00"), 2, TaxCategory.REDUCED, "CH-01", 500)


def test_quantity_problem_is_none_for_an_allowed_quantity():
    product = Product("PN-06", "Pen box", Decimal("5.00"), min_order_quantity=2, order_multiple=3)

    assert product.quantity_problem(6) is None
    assert product.quantity_problem(9) is None


def test_quantity_problem_names_a_quantity_below_the_minimum():
    product = Product("PN-06", "Pen box", Decimal("5.00"), min_order_quantity=4)

    assert "at least 4" in product.quantity_problem(3)


def test_quantity_problem_names_a_quantity_that_is_not_a_multiple():
    product = Product("PN-06", "Pen box", Decimal("5.00"), order_multiple=6)

    assert "multiples of 6" in product.quantity_problem(7)
