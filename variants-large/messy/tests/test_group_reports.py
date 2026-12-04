from datetime import date
from decimal import Decimal

import pytest

from conftest import make_customer
from invoicing import (
    Coupon,
    CouponBook,
    CustomerTier,
    Invoice,
    LineItem,
    dashboard,
    report_to_csv,
    revenue_by_country,
    revenue_by_tier,
    suggest_limit_from_spend,
    top_debtors,
    vat_return,
)
from ledger_helpers import ACME, BETA, ledger_with, make_invoice, make_payment

MARCH = (date(2026, 3, 1), date(2026, 3, 31))


def _invoice(number, customer, amount):
    invoice = Invoice(customer, issue_date=date(2026, 3, 2), number=number)
    invoice.add(LineItem("Chair", Decimal(amount), 1))
    return invoice


def test_revenue_by_country_groups_customers_and_sorts_by_net():
    ledger = ledger_with(
        _invoice("INV-1", make_customer("C-1", "A", country="DE", tax_exempt=True), "100.00"),
        _invoice("INV-2", make_customer("C-2", "B", country="DE", tax_exempt=True), "50.00"),
        _invoice("INV-3", make_customer("C-3", "C", country="FR", tax_exempt=True), "200.00"),
    )

    rows = revenue_by_country(ledger, *MARCH)

    assert [(r.key, r.customers, r.net) for r in rows] == [("FR", 1, Decimal("200.00")), ("DE", 2, Decimal("150.00"))]


def test_revenue_by_tier_uses_the_tier_on_the_documents():
    ledger = ledger_with(
        _invoice("INV-1", make_customer("C-1", "A", tier=CustomerTier.GOLD, tax_exempt=True), "100.00"),
        _invoice("INV-2", make_customer("C-2", "B", tax_exempt=True), "100.00"),
        _invoice("INV-3", make_customer("C-3", "C", tax_exempt=True), "10.00"),
    )

    rows = revenue_by_tier(ledger, *MARCH)

    assert [(r.key, r.customers, r.invoiced) for r in rows] == [("standard", 2, Decimal("110.00")), ("gold", 1, Decimal("90.00"))]


def test_group_revenue_of_an_empty_ledger_is_empty():
    assert revenue_by_country(ledger_with(), *MARCH) == () == revenue_by_tier(ledger_with(), *MARCH)


def test_top_debtors_are_sorted_by_open_amount():
    ledger = ledger_with(
        make_invoice("INV-1", "100.00", ACME, issue_date=date(2026, 1, 1)),
        make_invoice("INV-2", "40.00", ACME, issue_date=date(2026, 3, 1)),
        make_invoice("INV-3", "500.00", BETA, issue_date=date(2026, 3, 1)),
        make_invoice("INV-4", "10.00", make_customer("C-3", "Gamma", tax_exempt=True), issue_date=date(2026, 3, 1)),
    )
    ledger.record_payment(make_payment("10.00", date(2026, 3, 5), make_customer("C-3", "Gamma", tax_exempt=True)))

    debtors = top_debtors(ledger, date(2026, 3, 20), count=2)

    assert [(d.customer_id, d.open_amount, d.overdue_amount, d.oldest_due) for d in debtors] == [
        ("C-2", Decimal("500.00"), Decimal("0.00"), date(2026, 3, 31)),
        ("C-1", Decimal("140.00"), Decimal("100.00"), date(2026, 1, 31)),
    ]
    assert top_debtors(ledger, date(2026, 3, 20), count=0) == ()


def test_coupon_book_reports():
    book = CouponBook(
        [
            Coupon("A", percent_off=Decimal("10"), expires_on=date(2026, 4, 30), max_redemptions=5),
            Coupon("B", percent_off=Decimal("10"), expires_on=date(2026, 3, 15)),
            Coupon("C", percent_off=Decimal("10")),
        ]
    )
    customer = make_customer()
    for code in ("C", "A", "C"):
        book.redeem(code, customer, date(2026, 3, 1))

    assert [c.code for c in book.expiring_between(date(2026, 3, 1), date(2026, 4, 30))] == ["B", "A"]
    assert book.usage_report() == (("C", 2, None), ("A", 1, 5), ("B", 0, None))
    assert [c.code for c in book.purge_expired(date(2026, 4, 1))] == ["B"]
    assert "B" not in book and len(book) == 2


def test_suggested_limit_is_a_quarter_of_the_spend_but_not_below_the_tier_limit():
    standard = make_customer()

    assert suggest_limit_from_spend(standard, Decimal("10000.00")) == Decimal("2500.00")
    assert suggest_limit_from_spend(standard, Decimal("1000.00")) == Decimal("1000.00")
    assert suggest_limit_from_spend(make_customer(credit_limit=Decimal("77.00")), Decimal("99999.00")) == Decimal("77.00")


def test_record_reports_export_as_a_header_and_one_row():
    figures = dashboard(ledger_with(make_invoice("INV-1", "10.00", issue_date=date(2026, 3, 2))), date(2026, 3, 31))

    lines = report_to_csv(figures).splitlines()

    assert lines[0].startswith("on,revenue_to_date,credited_to_date")
    assert lines[1].startswith("2026-03-31,10.00,0.00")
    assert report_to_csv(vat_return(ledger_with(), *MARCH)).splitlines()[0].startswith("jurisdiction,start,end,standard_net")


def test_debtors_and_group_revenue_export_as_tables():
    ledger = ledger_with(make_invoice("INV-1", "100.00"))

    assert report_to_csv(top_debtors(ledger, date(2026, 4, 11))).splitlines() == [
        "customer_id,customer_name,open_amount,overdue_amount,oldest_due",
        "C-1,Acme Ltd,100.00,100.00,2026-04-01",
    ]
    assert report_to_csv(revenue_by_country(ledger, *MARCH)).splitlines()[1] == "DE,1,100.00,0.00,100.00"


def test_overdue_trend_shows_open_and_overdue_totals_per_day():
    from invoicing import overdue_trend

    ledger = ledger_with(make_invoice("INV-1", "100.00"), make_invoice("INV-2", "50.00", issue_date=date(2026, 3, 20)))

    trend = overdue_trend(ledger, [date(2026, 3, 25), date(2026, 4, 10), date(2026, 4, 25)])

    assert trend == (
        (date(2026, 3, 25), Decimal("150.00"), Decimal("0.00")),
        (date(2026, 4, 10), Decimal("150.00"), Decimal("100.00")),
        (date(2026, 4, 25), Decimal("150.00"), Decimal("150.00")),
    )
    assert overdue_trend(ledger, []) == ()


def test_receivables_are_the_open_amounts_of_a_day():
    ledger = ledger_with(make_invoice("INV-1", "100.00"), make_invoice("INV-2", "50.00", BETA))
    ledger.record_payment(make_payment("30.00", date(2026, 3, 20)))

    assert ledger.receivables() == Decimal("120.00")
    assert ledger.receivables(date(2026, 3, 10)) == Decimal("150.00")
    assert ledger_with().receivables() == Decimal("0.00")
