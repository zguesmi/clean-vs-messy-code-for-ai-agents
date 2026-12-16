from datetime import date
from decimal import Decimal

import pytest

from conftest import make_customer
from invoicing import (
    Coupon,
    CouponBook,
    CouponError,
    CustomerTier,
    Invoice,
    LineItem,
    Order,
    spend_to_next_tier,
    tier_for_spend,
)

DAY = date(2026, 3, 2)
GOLD = make_customer("C-G", "Gold Co", tier=CustomerTier.GOLD, tax_exempt=True)
STANDARD = make_customer("C-S", "Std Co", tax_exempt=True)


def _invoice(customer=STANDARD, amount="200.00"):
    invoice = Invoice(customer, issue_date=DAY)
    invoice.add(LineItem("Chair", Decimal(amount), 1))
    return invoice


def test_percentage_coupon_is_capped_by_max_discount():
    coupon = Coupon("BIG", percent_off=Decimal("50"), max_discount=Decimal("30.00"))

    invoice = _invoice()
    invoice.apply_coupon(coupon)

    assert invoice.totals.coupon_discount == Decimal("30.00")


def test_cap_does_not_raise_a_smaller_discount():
    coupon = Coupon("SMALL", percent_off=Decimal("5"), max_discount=Decimal("30.00"))

    assert coupon.discount_for(Decimal("200.00")) == Decimal("10.00")


def test_fixed_coupon_is_capped_too():
    coupon = Coupon("FIX", amount_off=Decimal("40.00"), max_discount=Decimal("25.00"))

    assert coupon.discount_for(Decimal("200.00")) == Decimal("25.00")


def test_max_discount_must_be_positive():
    with pytest.raises(ValueError):
        Coupon("BAD", percent_off=Decimal("5"), max_discount=Decimal("0"))


def test_coupon_cannot_start_after_it_expires():
    with pytest.raises(ValueError):
        Coupon("BAD", percent_off=Decimal("5"), starts_on=date(2026, 4, 1), expires_on=date(2026, 3, 1))


def test_coupon_is_not_valid_before_its_start():
    coupon = Coupon("LATER", percent_off=Decimal("5"), starts_on=date(2026, 3, 3))

    with pytest.raises(CouponError, match="starts on"):
        _invoice().apply_coupon(coupon)


def test_coupon_works_on_its_first_day():
    coupon = Coupon("NOW", percent_off=Decimal("5"), starts_on=DAY)

    invoice = _invoice()
    invoice.apply_coupon(coupon)

    assert invoice.coupon is coupon


def test_validity_covers_both_ends():
    coupon = Coupon("WINDOW", percent_off=Decimal("5"), starts_on=date(2026, 3, 1), expires_on=date(2026, 3, 31))

    assert [coupon.is_valid_on(day) for day in (date(2026, 2, 28), date(2026, 3, 1), date(2026, 3, 31), date(2026, 4, 1))] == [
        False,
        True,
        True,
        False,
    ]


def test_tier_coupon_is_refused_for_other_tiers():
    coupon = Coupon("GOLDONLY", percent_off=Decimal("5"), eligible_tiers={CustomerTier.GOLD})

    with pytest.raises(CouponError, match="not open"):
        _invoice(STANDARD).apply_coupon(coupon)


def test_tier_coupon_works_for_an_eligible_tier():
    coupon = Coupon("GOLDONLY", percent_off=Decimal("5"), eligible_tiers=[CustomerTier.GOLD])

    invoice = _invoice(GOLD)
    invoice.apply_coupon(coupon)

    assert invoice.coupon is coupon


def test_tier_coupon_is_refused_on_a_document_without_a_customer():
    coupon = Coupon("GOLDONLY", percent_off=Decimal("5"), eligible_tiers={CustomerTier.GOLD})

    with pytest.raises(CouponError):
        Invoice(issue_date=DAY).apply_coupon(coupon)


def test_orders_check_start_and_tier_too():
    order = Order(STANDARD, order_date=DAY)

    with pytest.raises(CouponError):
        order.apply_coupon(Coupon("LATER", percent_off=Decimal("5"), starts_on=date(2026, 4, 1)))
    with pytest.raises(CouponError):
        order.apply_coupon(Coupon("GOLDONLY", percent_off=Decimal("5"), eligible_tiers={CustomerTier.GOLD}))


@pytest.mark.parametrize("field", ["max_redemptions", "max_per_customer"])
@pytest.mark.parametrize("value", [0, -1, 1.5, True])
def test_redemption_limits_must_be_whole_numbers_of_one_or_more(field, value):
    with pytest.raises(ValueError):
        Coupon("BAD", percent_off=Decimal("5"), **{field: value})


def test_describe_shows_percentage_minimum_and_cap():
    coupon = Coupon("SAVE10", percent_off=Decimal("10.0"), minimum_subtotal=Decimal("50.00"), max_discount=Decimal("20.00"))

    assert coupon.describe() == "SAVE10: 10% off from 50.00, at most 20.00"


def test_describe_shows_a_fixed_amount():
    assert Coupon("FIVE", amount_off=Decimal("5.00")).describe() == "FIVE: 5.00 off"


def test_book_finds_coupons_ignoring_case():
    book = CouponBook([Coupon("SAVE10", percent_off=Decimal("10"))])

    assert book.get(" save10 ").code == "SAVE10"
    assert "save10" in book
    assert len(book) == 1


def test_book_rejects_a_second_coupon_with_the_same_code():
    book = CouponBook([Coupon("SAVE10", percent_off=Decimal("10"))])

    with pytest.raises(CouponError):
        book.add(Coupon("save10", percent_off=Decimal("20")))


def test_book_does_not_know_other_codes():
    with pytest.raises(CouponError, match="unknown coupon"):
        CouponBook().get("NOPE")


def test_redeem_counts_each_redemption():
    book = CouponBook([Coupon("SAVE10", percent_off=Decimal("10"))])

    book.redeem("SAVE10", STANDARD, DAY)
    book.redeem("SAVE10", GOLD, DAY)

    assert book.redemptions("SAVE10") == 2
    assert book.redemptions("SAVE10", "C-S") == 1


def test_redeem_stops_at_the_total_limit():
    book = CouponBook([Coupon("TWICE", percent_off=Decimal("10"), max_redemptions=2)])
    book.redeem("TWICE", STANDARD, DAY)
    book.redeem("TWICE", GOLD, DAY)

    with pytest.raises(CouponError, match="used up"):
        book.redeem("TWICE", STANDARD, DAY)


def test_redeem_stops_at_the_limit_per_customer():
    book = CouponBook([Coupon("ONCE", percent_off=Decimal("10"), max_per_customer=1)])
    book.redeem("ONCE", STANDARD, DAY)
    book.redeem("ONCE", GOLD, DAY)

    with pytest.raises(CouponError, match="too often"):
        book.redeem("ONCE", STANDARD, DAY)


def test_redeem_refuses_an_expired_coupon_without_counting_it():
    book = CouponBook([Coupon("OLD", percent_off=Decimal("10"), expires_on=date(2026, 3, 1))])

    with pytest.raises(CouponError, match="not valid"):
        book.redeem("OLD", STANDARD, DAY)

    assert book.redemptions("OLD") == 0


def test_redeem_refuses_a_tier_the_coupon_excludes():
    book = CouponBook([Coupon("GOLDONLY", percent_off=Decimal("10"), eligible_tiers={CustomerTier.GOLD})])

    with pytest.raises(CouponError, match="not open"):
        book.redeem("GOLDONLY", STANDARD, DAY)


def test_valid_on_lists_coupons_in_force_and_not_used_up():
    book = CouponBook(
        [
            Coupon("A", percent_off=Decimal("10")),
            Coupon("OLD", percent_off=Decimal("10"), expires_on=date(2026, 3, 1)),
            Coupon("ONE", percent_off=Decimal("10"), max_redemptions=1),
            Coupon("LATER", percent_off=Decimal("10"), starts_on=date(2026, 4, 1)),
        ]
    )
    book.redeem("ONE", STANDARD, DAY)

    assert [coupon.code for coupon in book.valid_on(DAY)] == ["A"]


@pytest.mark.parametrize(
    "spend, tier",
    [
        ("0.00", CustomerTier.STANDARD),
        ("4999.99", CustomerTier.STANDARD),
        ("5000.00", CustomerTier.SILVER),
        ("19999.99", CustomerTier.SILVER),
        ("20000.00", CustomerTier.GOLD),
        ("90000.00", CustomerTier.GOLD),
    ],
)
def test_tier_for_spend_follows_the_thresholds(spend, tier):
    assert tier_for_spend(Decimal(spend)) is tier


@pytest.mark.parametrize(
    "spend, missing",
    [("0.00", "5000.00"), ("4000.00", "1000.00"), ("5000.00", "15000.00"), ("19999.50", "0.50"), ("20000.00", None)],
)
def test_spend_to_next_tier_is_the_gap_to_the_next_threshold(spend, missing):
    expected = None if missing is None else Decimal(missing)

    assert spend_to_next_tier(Decimal(spend)) == expected
