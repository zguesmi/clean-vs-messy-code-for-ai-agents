from datetime import date
from decimal import Decimal

import pytest

from invoicing import Coupon


def test_coupon_code_is_stored_in_upper_case():
    assert Coupon(" save10 ", percent_off=Decimal("10")).code == "SAVE10"


def test_percentage_coupon_takes_percent_off_rounded_to_cents():
    coupon = Coupon("SAVE15", percent_off=Decimal("15"))

    assert coupon.discount_for(Decimal("10.10")) == Decimal("1.52")


def test_fixed_coupon_takes_its_amount_off():
    coupon = Coupon("FIVEOFF", amount_off=Decimal("5.00"))

    assert coupon.discount_for(Decimal("30.00")) == Decimal("5.00")


def test_fixed_coupon_never_takes_off_more_than_the_amount():
    coupon = Coupon("FIVEOFF", amount_off=Decimal("5.00"))

    assert coupon.discount_for(Decimal("3.20")) == Decimal("3.20")


def test_coupon_gives_nothing_below_its_minimum_spend():
    coupon = Coupon("BIG", percent_off=Decimal("10"), minimum_subtotal=Decimal("100.00"))

    assert coupon.discount_for(Decimal("99.99")) == Decimal("0.00")
    assert coupon.discount_for(Decimal("100.00")) == Decimal("10.00")


def test_coupon_is_valid_up_to_and_including_its_expiry_date():
    coupon = Coupon("XMAS", percent_off=Decimal("10"), expires_on=date(2026, 12, 31))

    assert not coupon.is_expired_on(date(2026, 12, 31))
    assert coupon.is_expired_on(date(2027, 1, 1))


def test_coupon_without_expiry_date_never_expires():
    assert not Coupon("ALWAYS", percent_off=Decimal("5")).is_expired_on(date(2099, 1, 1))


@pytest.mark.parametrize(
    "kwargs",
    [
        {},
        {"percent_off": Decimal("10"), "amount_off": Decimal("5")},
        {"percent_off": Decimal("0")},
        {"percent_off": Decimal("101")},
        {"amount_off": Decimal("0")},
        {"percent_off": Decimal("10"), "minimum_subtotal": Decimal("-1")},
    ],
)
def test_coupon_rejects_invalid_terms(kwargs):
    with pytest.raises(ValueError):
        Coupon("BAD", **kwargs)


def test_coupon_rejects_empty_code():
    with pytest.raises(ValueError):
        Coupon(" ", percent_off=Decimal("10"))
