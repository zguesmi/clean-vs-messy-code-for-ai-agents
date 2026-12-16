from datetime import date
from decimal import Decimal

import pytest

from conftest import DAY, make_customer
from invoicing import (
    Coupon,
    CouponError,
    CreditLimitError,
    CustomerTier,
    InvoicingError,
    LineItem,
    Order,
    OrderError,
    OrderStatus,
    PriceList,
    TaxCategory,
    UnknownJurisdictionError,
)


def _order(customer=None, **kwargs) -> Order:
    return Order(customer or make_customer(), order_date=DAY, number="ORD-1", **kwargs)


def _filled_order(customer=None) -> Order:
    order = _order(customer)
    order.add(LineItem("Notebook", Decimal("2.50"), 4, sku="NB-01"))
    order.add(LineItem("Pen", Decimal("1.20"), 3, sku="PN-01"))
    return order


def test_new_order_is_an_empty_draft():
    order = _order()

    assert order.status is OrderStatus.DRAFT
    assert order.line_items == ()
    assert order.total == Decimal("0.00")


def test_order_keeps_its_fields():
    customer = make_customer()

    order = Order(customer, order_date=DAY, number="  ORD-5 ")

    assert order.customer == customer
    assert order.order_date == DAY
    assert order.number == "ORD-5"


def test_order_date_defaults_to_today():
    assert Order(make_customer()).order_date == date.today()


def test_order_number_defaults_to_empty():
    assert Order(make_customer()).number == ""


def test_order_lists_lines_in_the_order_added():
    order = _filled_order()

    assert [line.description for line in order.line_items] == ["Notebook", "Pen"]


def test_order_total_sums_lines_and_adds_tax():
    # 10.00 + 3.60 = 13.60, tax 19% = 2.584 rounds to 2.58
    order = _filled_order()

    assert order.totals.subtotal == Decimal("13.60")
    assert order.totals.tax == Decimal("2.58")
    assert order.total == Decimal("16.18")


def test_order_of_a_tax_exempt_customer_has_no_tax():
    order = _filled_order(make_customer(tax_exempt=True))

    assert order.totals.tax_lines == ()
    assert order.total == Decimal("13.60")


def test_order_applies_the_tier_discount_before_tax():
    # 13.60 - 10% = 12.24, tax 19% = 2.3256 rounds to 2.33
    order = _filled_order(make_customer(tier=CustomerTier.GOLD))

    assert order.totals.tier_discount == Decimal("1.36")
    assert order.totals.tax == Decimal("2.33")
    assert order.total == Decimal("14.57")


def test_order_applies_a_coupon_before_tax():
    order = _filled_order()
    order.apply_coupon(Coupon("SAVE", amount_off=Decimal("3.60")))

    # 13.60 - 3.60 = 10.00, tax 1.90
    assert order.totals.coupon_discount == Decimal("3.60")
    assert order.total == Decimal("11.90")


def test_order_with_regional_tax_uses_the_region_rate():
    order = Order(make_customer(country="US", region="CA"), order_date=DAY)
    order.add(LineItem("Notebook", Decimal("4.00"), 1))

    assert order.totals.tax_lines[0].rate == Decimal("0.0725")
    assert order.totals.tax == Decimal("0.29")


def test_order_for_an_unknown_jurisdiction_fails_at_creation():
    with pytest.raises(UnknownJurisdictionError):
        Order(make_customer(country="JP"))


def test_order_for_a_tax_exempt_customer_in_an_unknown_jurisdiction_is_fine():
    assert Order(make_customer(country="JP", tax_exempt=True)).total == Decimal("0.00")


def test_order_adds_a_product_at_list_price(notebook):
    order = _order()

    line = order.add_product(notebook, 4)

    assert order.line_items == (line,)
    assert line.sku == "NB-01"
    assert order.total == Decimal("11.90")


def test_order_adds_a_product_at_the_contract_price(notebook):
    order = _order()

    line = order.add_product(notebook, 2, price_list=PriceList({"NB-01": Decimal("2.00")}))

    assert line.unit_price == Decimal("2.00")


def test_order_removes_a_line():
    order = _filled_order()
    pens = order.line_items[1]

    order.remove(pens)

    assert [line.description for line in order.line_items] == ["Notebook"]


def test_removing_a_line_the_order_does_not_have_fails():
    with pytest.raises(InvoicingError, match="order has no line"):
        _order().remove(LineItem("Pen", Decimal("1.20"), 1))


def test_order_takes_one_coupon_only():
    order = _order()
    order.apply_coupon(Coupon("ONE", percent_off=Decimal("10")))

    with pytest.raises(CouponError, match="already applied"):
        order.apply_coupon(Coupon("TWO", percent_off=Decimal("5")))


def test_order_rejects_a_coupon_expired_on_the_order_date():
    with pytest.raises(CouponError, match="expired"):
        _order().apply_coupon(Coupon("OLD", percent_off=Decimal("10"), expires_on=date(2026, 3, 1)))


def test_order_accepts_a_coupon_that_expires_on_the_order_date():
    order = _order()

    order.apply_coupon(Coupon("LAST", percent_off=Decimal("10"), expires_on=DAY))

    assert order.coupon.code == "LAST"


def test_order_removes_its_coupon():
    order = _filled_order()
    order.apply_coupon(Coupon("SAVE", amount_off=Decimal("3.60")))

    order.remove_coupon()

    assert order.coupon is None
    assert order.totals.coupon_discount == Decimal("0.00")


def test_confirm_makes_the_order_confirmed():
    order = _filled_order()

    order.confirm()

    assert order.status is OrderStatus.CONFIRMED


def test_confirmed_order_cannot_take_lines():
    order = _filled_order()
    order.confirm()

    with pytest.raises(OrderError, match="confirmed"):
        order.add(LineItem("Pen", Decimal("1.20"), 1, sku="PN-01"))


def test_confirmed_order_cannot_take_products(notebook):
    order = _filled_order()
    order.confirm()

    with pytest.raises(OrderError):
        order.add_product(notebook, 1)


def test_confirmed_order_cannot_lose_lines():
    order = _filled_order()
    line = order.line_items[0]
    order.confirm()

    with pytest.raises(OrderError):
        order.remove(line)


def test_confirmed_order_cannot_change_its_coupon():
    order = _filled_order()
    order.confirm()

    with pytest.raises(OrderError):
        order.apply_coupon(Coupon("LATE", percent_off=Decimal("10")))
    with pytest.raises(OrderError):
        order.remove_coupon()


def test_order_without_lines_cannot_be_confirmed():
    with pytest.raises(OrderError, match="at least one line"):
        _order().confirm()


def test_order_with_a_line_without_sku_cannot_be_confirmed():
    order = _order()
    order.add(LineItem("Custom work", Decimal("50.00"), 1))

    with pytest.raises(OrderError, match="no SKU"):
        order.confirm()
    assert order.status is OrderStatus.DRAFT


def test_order_cannot_be_confirmed_twice():
    order = _filled_order()
    order.confirm()

    with pytest.raises(OrderError, match="confirmed cannot become confirmed"):
        order.confirm()


def test_draft_order_can_be_cancelled():
    order = _filled_order()

    order.cancel()

    assert order.status is OrderStatus.CANCELLED


def test_confirmed_order_can_be_cancelled():
    order = _filled_order()
    order.confirm()

    order.cancel()

    assert order.status is OrderStatus.CANCELLED


def test_cancelled_order_cannot_be_confirmed():
    order = _filled_order()
    order.cancel()

    with pytest.raises(OrderError):
        order.confirm()


def test_cancelled_order_cannot_be_cancelled_again():
    order = _filled_order()
    order.cancel()

    with pytest.raises(OrderError):
        order.cancel()


def test_cancelled_order_cannot_change():
    order = _filled_order()
    order.cancel()

    with pytest.raises(OrderError):
        order.add(LineItem("Pen", Decimal("1.20"), 1, sku="PN-01"))


def test_order_error_is_an_invoicing_error():
    assert issubclass(OrderError, InvoicingError)


def test_order_status_has_five_values():
    assert {status.name for status in OrderStatus} == {"DRAFT", "CONFIRMED", "PARTLY_SHIPPED", "SHIPPED", "CANCELLED"}


# Credit limits


def test_standard_customer_may_order_up_to_1000():
    order = _order()
    order.add(LineItem("Chair", Decimal("1000.00"), 1, TaxCategory.ZERO, "CH-01"))

    order.confirm()

    assert order.status is OrderStatus.CONFIRMED


def test_standard_customer_cannot_order_above_1000():
    order = _order()
    order.add(LineItem("Chair", Decimal("1000.01"), 1, TaxCategory.ZERO, "CH-01"))

    with pytest.raises(CreditLimitError, match="1,000.00"):
        order.confirm()
    assert order.status is OrderStatus.DRAFT


def test_credit_limit_checks_the_total_with_tax():
    order = _order()
    order.add(LineItem("Chair", Decimal("900.00"), 1, sku="CH-01"))

    # 900.00 + 19% = 1,071.00
    with pytest.raises(CreditLimitError):
        order.confirm()


def test_credit_limit_checks_the_total_after_discounts():
    order = _order(make_customer(tier=CustomerTier.GOLD, tax_exempt=True))
    order.add(LineItem("Machine", Decimal("22000.00"), 1, sku="MA-01"))

    # 22,000.00 - 10% = 19,800.00, below the gold limit of 20,000.00
    order.confirm()

    assert order.total == Decimal("19800.00")


def test_silver_customer_may_order_up_to_5000():
    order = _order(make_customer(tier=CustomerTier.SILVER, tax_exempt=True))
    order.add(LineItem("Machine", Decimal("5263.16"), 1, sku="MA-01"))

    # 5,263.16 - 263.16 = 5,000.00, exactly at the limit
    order.confirm()


def test_silver_customer_cannot_order_above_5000():
    order = _order(make_customer(tier=CustomerTier.SILVER, tax_exempt=True))
    order.add(LineItem("Machine", Decimal("5300.00"), 1, sku="MA-01"))

    with pytest.raises(CreditLimitError):
        order.confirm()


def test_gold_customer_cannot_order_above_20000():
    order = _order(make_customer(tier=CustomerTier.GOLD, tax_exempt=True))
    order.add(LineItem("Machine", Decimal("22300.00"), 1, sku="MA-01"))

    with pytest.raises(CreditLimitError):
        order.confirm()


def test_own_credit_limit_wins_over_the_tier_limit():
    order = _order(make_customer(tax_exempt=True, credit_limit=Decimal("50.00")))
    order.add(LineItem("Chair", Decimal("50.01"), 1, sku="CH-01"))

    with pytest.raises(CreditLimitError):
        order.confirm()


def test_own_credit_limit_may_be_higher_than_the_tier_limit():
    order = _order(make_customer(tax_exempt=True, credit_limit=Decimal("3000.00")))
    order.add(LineItem("Chair", Decimal("2500.00"), 1, sku="CH-01"))

    order.confirm()


def test_credit_limit_error_is_an_invoicing_error():
    assert issubclass(CreditLimitError, InvoicingError)
