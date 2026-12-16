from datetime import date
from decimal import Decimal

import pytest

from conftest import make_customer
from invoicing import CreditLimitError, CustomerTier, LineItem, Order


def _order(customer, amount):
    order = Order(customer, order_date=date(2026, 3, 2))
    order.add(LineItem("Chair", Decimal(amount), 1, sku="CH-01"))
    return order


def test_credit_check_reports_limit_total_and_room_left():
    customer = make_customer(tax_exempt=True)

    check = _order(customer, "400.00").credit_check()

    assert (check.limit, check.requested, check.outstanding) == (Decimal("1000.00"), Decimal("400.00"), Decimal("0.00"))
    assert check.exposure == Decimal("400.00")
    assert check.available == Decimal("600.00")
    assert check.utilization == Decimal("0.4")
    assert check.status == "ok"


def test_outstanding_balance_counts_against_the_limit():
    check = _order(make_customer(tax_exempt=True), "400.00").credit_check(outstanding=Decimal("500.00"))

    assert check.exposure == Decimal("900.00")
    assert check.available == Decimal("100.00")


def test_status_is_warning_from_eighty_percent():
    customer = make_customer(tax_exempt=True)

    assert _order(customer, "799.99").credit_check().status == "ok"
    assert _order(customer, "800.00").credit_check().status == "warning"
    assert _order(customer, "1000.00").credit_check().status == "warning"


def test_status_is_over_above_the_limit():
    check = _order(make_customer(tax_exempt=True), "1000.01").credit_check()

    assert check.status == "over"
    assert check.available == Decimal("0.00")


def test_available_never_goes_below_zero():
    check = _order(make_customer(tax_exempt=True), "100.00").credit_check(outstanding=Decimal("5000.00"))

    assert check.available == Decimal("0.00")


def test_utilization_of_a_zero_limit_is_none_for_nothing_and_over_for_anything():
    customer = make_customer(tax_exempt=True, credit_limit=Decimal("0"))

    assert _order(customer, "0.00").credit_check().utilization is None
    assert _order(customer, "1.00").credit_check().status == "over"


def test_confirm_counts_the_outstanding_balance():
    order = _order(make_customer(tax_exempt=True), "400.00")

    with pytest.raises(CreditLimitError):
        order.confirm(outstanding=Decimal("700.00"))


def test_confirm_passes_at_exactly_the_limit_with_outstanding_balance():
    order = _order(make_customer(tax_exempt=True), "400.00")

    order.confirm(outstanding=Decimal("600.00"))


def test_outstanding_balance_must_not_be_negative():
    with pytest.raises(ValueError):
        _order(make_customer(tax_exempt=True), "10.00").credit_check(outstanding=Decimal("-1"))


def test_tier_sets_the_limit_when_the_customer_has_none():
    gold = make_customer(tier=CustomerTier.GOLD, tax_exempt=True)

    assert _order(gold, "10.00").credit_check().limit == Decimal("20000.00")
