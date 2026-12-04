from datetime import date
from decimal import Decimal

import pytest

from conftest import make_customer
from invoicing import (
    Address,
    BillingPeriod,
    CreditNote,
    Customer,
    DEFAULT_TAX_TABLE,
    Invoice,
    LineItem,
    Plan,
    Subscription,
    SubscriptionError,
    TaxCategory,
    calculate_totals_from_gross,
    eu_consumer_sales,
    render_revenue_chart,
    renewals_due_soon,
    revenue_by_quarter,
    statement_run,
)
from ledger_helpers import ACME, BETA, ledger_with, make_invoice, make_payment

MARCH = (date(2026, 3, 1), date(2026, 3, 31))


def test_statement_run_has_a_statement_per_customer_with_activity_or_balance():
    ledger = ledger_with(
        make_invoice("INV-1", "100.00", ACME),
        make_invoice("INV-2", "40.00", BETA, issue_date=date(2026, 1, 5)),
        make_invoice("INV-3", "10.00", make_customer("C-3", "Gamma", tax_exempt=True), issue_date=date(2026, 1, 5)),
    )
    ledger.record_payment(make_payment("10.00", date(2026, 2, 1), make_customer("C-3", "Gamma", tax_exempt=True)))

    statements = statement_run(ledger, *MARCH)

    assert [s.customer_id for s in statements] == ["C-1", "C-2"]
    assert [s.customer_id for s in statement_run(ledger, *MARCH, only_with_activity=False)] == ["C-1", "C-2", "C-3"]


def _consumer(country, customer_id="C-9"):
    return Customer(customer_id, f"Buyer {country}", Address(country))


def _sale(number, customer, amount, day=date(2026, 3, 5)):
    invoice = Invoice(customer, issue_date=day, number=number)
    invoice.add(LineItem("Chair", Decimal(amount), 1))
    return invoice


def test_eu_consumer_sales_by_country_without_home_business_and_exempt_sales():
    business = Customer("C-8", "Paris SA", Address("FR"), vat_id="FR12345678901")
    ledger = ledger_with(
        _sale("INV-1", _consumer("FR", "C-1"), "100.00"),
        _sale("INV-2", _consumer("FR", "C-2"), "50.00"),
        _sale("INV-3", _consumer("NL", "C-3"), "100.00"),
        _sale("INV-4", _consumer("DE", "C-4"), "100.00"),
        _sale("INV-5", business, "100.00"),
        _sale("INV-6", Customer("C-5", "Buyer US", Address("US", "CA")), "100.00"),
        _sale("INV-7", make_customer("C-6", "Exempt", country="FR", tax_exempt=True), "100.00"),
    )
    ledger.record_credit_note(CreditNote(_consumer("FR", "C-2"), "CN-1", [LineItem("Chair", Decimal("50.00"), 1)], invoice_number="INV-2", issue_date=date(2026, 3, 9)))

    rows = eu_consumer_sales(ledger, *MARCH)

    assert [(r.country, r.net, r.tax) for r in rows] == [("FR", Decimal("100.00"), Decimal("20.00")), ("NL", Decimal("100.00"), Decimal("21.00"))]


def test_totals_from_gross_prices_take_the_tax_out_of_the_prices():
    customer = make_customer()
    lines = [LineItem("Chair", Decimal("119.00"), 1), LineItem("Book", Decimal("107.00"), 1, TaxCategory.REDUCED)]

    totals = calculate_totals_from_gross(lines, customer, None, DEFAULT_TAX_TABLE)

    assert (totals.subtotal, totals.tax, totals.total) == (Decimal("200.00"), Decimal("26.00"), Decimal("226.00"))


def test_totals_from_gross_prices_keep_prices_without_tax():
    lines = [LineItem("Chair", Decimal("119.00"), 1)]

    assert calculate_totals_from_gross(lines, make_customer(tax_exempt=True), None, DEFAULT_TAX_TABLE).total == Decimal("119.00")
    assert calculate_totals_from_gross(lines, None, None, DEFAULT_TAX_TABLE).total == Decimal("119.00")


def test_revenue_chart_scales_the_bars_to_the_best_period():
    ledger = ledger_with(make_invoice("INV-1", "100.00"), make_invoice("INV-2", "50.00", issue_date=date(2026, 5, 1)))

    text = render_revenue_chart(revenue_by_quarter(ledger, 2026), "Revenue 2026")

    lines = text.splitlines()
    assert lines[0] == "Revenue 2026"
    assert lines[2] == "2026-Q1 #################### " + "      100.00"
    assert lines[3].startswith("2026-Q2 ##########..........") and lines[3].endswith("50.00")
    assert lines[4] == "2026-Q3 .................... " + "        0.00"


def test_revenue_chart_without_revenue_has_empty_bars():
    text = render_revenue_chart(revenue_by_quarter(ledger_with(), 2026))

    assert "#" not in text


PRO = Plan("PRO", "Pro", Decimal("30.00"))
BIG = Plan("BIG", "Big", Decimal("60.00"))


def test_scheduled_plan_change_applies_from_the_next_period():
    subscription = Subscription(make_customer(tax_exempt=True), PRO, date(2026, 1, 1))

    first_day = subscription.schedule_plan_change(BIG, date(2026, 1, 10))

    assert first_day == date(2026, 2, 1) and subscription.scheduled_plan is BIG
    assert subscription.renew(date(2026, 1, 1)).total == Decimal("30.00")
    assert subscription.renew(date(2026, 2, 1)).total == Decimal("60.00")
    assert subscription.plan is BIG and subscription.scheduled_plan is None


def test_scheduled_plan_change_can_be_taken_back_and_is_checked():
    subscription = Subscription(make_customer(tax_exempt=True), PRO, date(2026, 1, 1))
    subscription.schedule_plan_change(BIG, date(2026, 1, 10))
    subscription.cancel_scheduled_plan_change()

    assert subscription.renew(date(2026, 2, 1)).total == Decimal("30.00")
    with pytest.raises(SubscriptionError):
        subscription.cancel_scheduled_plan_change()
    with pytest.raises(SubscriptionError, match="already"):
        subscription.schedule_plan_change(PRO, date(2026, 2, 5))
    with pytest.raises(SubscriptionError, match="billing period"):
        subscription.schedule_plan_change(Plan("YR", "Yearly", Decimal("300.00"), BillingPeriod.YEARLY), date(2026, 2, 5))


def test_renewals_due_soon_are_sorted_by_day_and_customer():
    customer = make_customer(tax_exempt=True)
    a = Subscription(make_customer("C-2", "B", tax_exempt=True), PRO, date(2026, 1, 20))
    b = Subscription(make_customer("C-1", "A", tax_exempt=True), PRO, date(2026, 1, 20))
    c = Subscription(customer, PRO, date(2026, 1, 25))
    d = Subscription(customer, PRO, date(2026, 1, 2))
    e = Subscription(customer, PRO, date(2026, 6, 1))
    paused = Subscription(customer, PRO, date(2026, 1, 21))
    paused.pause(date(2026, 1, 22))

    due = renewals_due_soon([a, b, c, d, e, paused], date(2026, 2, 15), days_ahead=10)

    assert [(s.customer.customer_id, day) for s, day in due] == [("C-1", date(2026, 2, 20)), ("C-2", date(2026, 2, 20)), ("C-1", date(2026, 2, 25))]


def test_renewals_due_soon_needs_a_non_negative_window():
    with pytest.raises(ValueError):
        renewals_due_soon([], date(2026, 2, 15), days_ahead=-1)
