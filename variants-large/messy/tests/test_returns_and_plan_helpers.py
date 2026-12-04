from datetime import date
from decimal import Decimal

import pytest

from conftest import make_customer
from invoicing import (
    BillingPeriod,
    DEFAULT_SHIPPING_RATES,
    Invoice,
    LineItem,
    Order,
    OrderError,
    Plan,
    ShippingRates,
    account_summary,
    customer_statement,
    render_full_statement,
    render_statements,
    statement_run,
)
from ledger_helpers import ledger_with, make_invoice

DAY = date(2026, 3, 2)


def test_shipping_rates_describe_themselves():
    assert DEFAULT_SHIPPING_RATES.describe() == (
        "1 to 500 g: 4.90",
        "501 to 2000 g: 7.90",
        "2001 to 10000 g: 14.90",
        "10001 to 30000 g: 29.90",
        "Free from 100.00",
        "Outside DE: plus 10.00",
    )
    assert ShippingRates([(100, Decimal("1.00"))]).describe() == ("1 to 100 g: 1.00",)


def test_band_for_a_weight():
    assert DEFAULT_SHIPPING_RATES.band_for(0) == (500, Decimal("4.90"))
    assert DEFAULT_SHIPPING_RATES.band_for(2001) == (10000, Decimal("14.90"))
    assert DEFAULT_SHIPPING_RATES.band_for(30001) is None


def test_plan_helpers():
    plan = Plan("PRO", "Pro", Decimal("31.00"), trial_days=14, setup_fee=Decimal("99.00"), included_seats=3, extra_seat_price=Decimal("5.00"))
    yearly = Plan("YR", "Yearly", Decimal("300.00"), BillingPeriod.YEARLY)

    assert plan.annual_price == Decimal("372.00") and yearly.annual_price == Decimal("300.00")
    assert plan.describe() == "PRO Pro, 31.00 per month, 14 days trial, setup fee 99.00, 3 seats included, 5.00 per extra seat"
    assert yearly.describe() == "YR Yearly, 300.00 per year"
    assert plan.with_price(Decimal("10.00")).price == Decimal("10.00") and plan.with_trial(0).trial_days == 0
    assert Plan("F", "Free", Decimal("0")).is_free and not plan.is_free
    assert not Plan("F", "Free", Decimal("0"), setup_fee=Decimal("1")).is_free


def test_line_split_and_merge():
    line = LineItem("Chair", Decimal("100.00"), 5, sku="CH-01")

    shipped, rest = line.split(2)

    assert (shipped.quantity, rest.quantity) == (2, 3)
    assert shipped.merged_with(rest) == line
    for quantity in (0, 5, 9):
        with pytest.raises(ValueError):
            line.split(quantity)
    with pytest.raises(ValueError, match="same goods"):
        shipped.merged_with(line.with_unit_price(Decimal("90.00")))


def test_order_removes_a_sku_and_lists_its_skus():
    order = Order(make_customer(tax_exempt=True), order_date=DAY)
    order.add(LineItem("Chair", Decimal("10.00"), 1, sku="CH-01"))
    order.add(LineItem("Desk", Decimal("10.00"), 1, sku="DK-01"))
    order.add(LineItem("Chair", Decimal("12.00"), 1, sku="CH-01"))
    order.add(LineItem("Service", Decimal("10.00"), 1))

    assert order.skus() == ("CH-01", "DK-01")
    assert order.remove_sku("ch-01") == 2
    assert order.skus() == ("DK-01",)
    assert order.remove_sku("XX") == 0
    assert order.remove_sku("") == 1
    order.confirm()
    with pytest.raises(OrderError):
        order.remove_sku("DK-01")


def test_full_statement_and_statement_pages():
    ledger = ledger_with(make_invoice("INV-1", "100.00"))
    statement = customer_statement(ledger, "C-1", date(2026, 3, 1), date(2026, 3, 31))
    summary = account_summary(ledger, "C-1", date(2026, 3, 31))

    text = render_full_statement(statement, summary)

    assert text.splitlines()[-5] == "Account"
    assert text.splitlines()[-4:] == ["  Balance:           100.00", "  Open invoices:     100.00", "  Overdue:           0.00", "  Credit on account: 0.00"]
    pages = render_statements(statement_run(ledger, date(2026, 3, 1), date(2026, 3, 31)))
    assert pages == render_statements([statement])
    assert render_statements([statement, statement], "\n=====\n").count("=====") == 1
    assert render_statements([]) == ""
