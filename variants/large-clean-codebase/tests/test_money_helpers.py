from decimal import Decimal

import pytest

from invoicing import allocate_amount, parse_amount, split_amount


def test_split_amount_divides_evenly_when_it_can():
    assert split_amount(Decimal("30.00"), 3) == (Decimal("10.00"), Decimal("10.00"), Decimal("10.00"))


def test_split_amount_gives_leftover_cents_to_the_first_parts():
    assert split_amount(Decimal("100.00"), 3) == (Decimal("33.34"), Decimal("33.33"), Decimal("33.33"))


def test_split_amount_parts_add_up_to_the_amount():
    parts = split_amount(Decimal("0.05"), 7)

    assert sum(parts) == Decimal("0.05")
    assert parts == (Decimal("0.01"),) * 5 + (Decimal("0.00"),) * 2


def test_split_amount_into_one_part_is_the_amount():
    assert split_amount(Decimal("12.34"), 1) == (Decimal("12.34"),)


@pytest.mark.parametrize("parts", [0, -1])
def test_split_amount_needs_at_least_one_part(parts):
    with pytest.raises(ValueError):
        split_amount(Decimal("10.00"), parts)


def test_split_amount_rejects_a_negative_amount():
    with pytest.raises(ValueError):
        split_amount(Decimal("-1.00"), 2)


def test_allocate_amount_follows_the_weights():
    assert allocate_amount(Decimal("100.00"), [1, 3]) == (Decimal("25.00"), Decimal("75.00"))


def test_allocate_amount_gives_leftover_cents_to_the_largest_remainders():
    assert allocate_amount(Decimal("10.00"), [1, 1, 1]) == (Decimal("3.34"), Decimal("3.33"), Decimal("3.33"))
    assert allocate_amount(Decimal("0.10"), [Decimal("1.5"), Decimal("1.5"), Decimal("7")]) == (
        Decimal("0.02"),
        Decimal("0.01"),
        Decimal("0.07"),
    )


def test_allocate_amount_gives_a_zero_weight_nothing():
    assert allocate_amount(Decimal("9.99"), [0, 1, 0]) == (Decimal("0.00"), Decimal("9.99"), Decimal("0.00"))


def test_allocate_amount_needs_a_positive_weight_sum():
    with pytest.raises(ValueError):
        allocate_amount(Decimal("9.99"), [0, 0])
    with pytest.raises(ValueError):
        allocate_amount(Decimal("9.99"), [])


def test_allocate_amount_rejects_negative_weights():
    with pytest.raises(ValueError):
        allocate_amount(Decimal("9.99"), [1, -1])


@pytest.mark.parametrize(
    "text, expected",
    [
        ("12", "12"),
        (" 12.50 ", "12.50"),
        ("1,234.50", "1234.50"),
        ("0.5", "0.5"),
        ("-3.20", "-3.20"),
    ],
)
def test_parse_amount_reads_plain_and_grouped_numbers(text, expected):
    assert parse_amount(text) == Decimal(expected)


@pytest.mark.parametrize("text", ["", "  ", "abc", "1.2.3", "12,5", "1e3", "NaN", "$5"])
def test_parse_amount_rejects_other_text(text):
    with pytest.raises(ValueError):
        parse_amount(text)


def test_parse_amount_rejects_a_non_string():
    with pytest.raises(TypeError):
        parse_amount(12.5)
