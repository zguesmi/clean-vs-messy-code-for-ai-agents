from datetime import date
from decimal import Decimal

import pytest

from conftest import make_customer
from invoicing import CreditNote, CustomerTier, Invoice, Ledger, LineItem, TaxCategory, revenue_report
from ledger_helpers import ACME, ledger_with, make_invoice

START = date(2026, 3, 1)
END = date(2026, 3, 31)


def _credit(number="CN-1", amount="20.00", invoice_number="INV-1", day=date(2026, 3, 10), customer=ACME):
    return CreditNote(customer, number, [LineItem("Chair", Decimal(amount), 1)], invoice_number=invoice_number, issue_date=day)


def test_empty_ledger_has_no_revenue():
    report = revenue_report(Ledger(), START, END)

    assert report.invoiced == Decimal("0.00")
    assert report.credited == Decimal("0.00")
    assert report.net == Decimal("0.00")
    assert report.rows == ()


def test_report_remembers_its_period():
    report = revenue_report(Ledger(), START, END)

    assert (report.start, report.end) == (START, END)


def test_period_must_not_end_before_it_starts():
    with pytest.raises(ValueError):
        revenue_report(Ledger(), END, START)


def test_invoiced_revenue_is_the_net_without_tax():
    taxed = make_customer("C-9", "Taxed", country="DE")
    invoice = Invoice(taxed, issue_date=date(2026, 3, 5), number="INV-9")
    invoice.add(LineItem("Chair", Decimal("100.00"), 1))
    report = revenue_report(ledger_with(invoice), START, END)

    assert invoice.total == Decimal("119.00")
    assert report.invoiced == Decimal("100.00")


def test_discounts_come_off_the_revenue():
    gold = make_customer("C-9", "Gold", tier=CustomerTier.GOLD, tax_exempt=True)
    invoice = Invoice(gold, issue_date=date(2026, 3, 5), number="INV-9")
    invoice.add(LineItem("Chair", Decimal("100.00"), 1))

    assert revenue_report(ledger_with(invoice), START, END).invoiced == Decimal("90.00")


def test_period_ends_are_included():
    ledger = ledger_with(
        make_invoice("INV-1", "10.00", issue_date=START),
        make_invoice("INV-2", "20.00", issue_date=END),
        make_invoice("INV-3", "40.00", issue_date=date(2026, 4, 1)),
        make_invoice("INV-4", "80.00", issue_date=date(2026, 2, 28)),
    )

    assert revenue_report(ledger, START, END).invoiced == Decimal("30.00")


def test_credit_notes_in_the_period_lower_the_net_revenue():
    ledger = ledger_with(make_invoice())
    ledger.record_credit_note(_credit())

    report = revenue_report(ledger, START, END)

    assert report.credited == Decimal("20.00")
    assert report.net == Decimal("80.00")


def test_credit_note_outside_the_period_is_left_out():
    ledger = ledger_with(make_invoice())
    ledger.record_credit_note(_credit(day=date(2026, 4, 2)))

    assert revenue_report(ledger, START, END).credited == Decimal("0.00")


def test_rows_split_the_revenue_by_tax_category():
    invoice = Invoice(ACME, issue_date=date(2026, 3, 5), number="INV-1")
    invoice.add(LineItem("Chair", Decimal("100.00"), 1))
    invoice.add(LineItem("Book", Decimal("20.00"), 2, TaxCategory.REDUCED))
    ledger = ledger_with(invoice)

    report = revenue_report(ledger, START, END)

    by_category = {row.category: row for row in report.rows}
    assert by_category[TaxCategory.STANDARD].invoiced == Decimal("100.00")
    assert by_category[TaxCategory.REDUCED].invoiced == Decimal("40.00")
    assert report.invoiced == Decimal("140.00")


def test_rows_follow_the_tax_category_order():
    invoice = Invoice(ACME, issue_date=date(2026, 3, 5), number="INV-1")
    invoice.add(LineItem("Fee", Decimal("5.00"), 1, TaxCategory.ZERO))
    invoice.add(LineItem("Chair", Decimal("100.00"), 1))
    report = revenue_report(ledger_with(invoice), START, END)

    assert [row.category for row in report.rows] == [TaxCategory.STANDARD, TaxCategory.ZERO]


def test_credit_note_reduces_its_category_row():
    ledger = ledger_with(make_invoice())
    ledger.record_credit_note(_credit(amount="25.00"))

    (row,) = revenue_report(ledger, START, END).rows

    assert (row.invoiced, row.credited, row.net) == (Decimal("100.00"), Decimal("25.00"), Decimal("75.00"))


def test_category_rows_add_up_to_the_report_totals():
    invoice = Invoice(make_customer("C-9", "Gold", tier=CustomerTier.SILVER, tax_exempt=True), issue_date=date(2026, 3, 5), number="INV-9")
    invoice.add(LineItem("Chair", Decimal("33.33"), 3))
    invoice.add(LineItem("Book", Decimal("7.77"), 3, TaxCategory.REDUCED))
    report = revenue_report(ledger_with(invoice), START, END)

    assert sum(row.net for row in report.rows) == report.net
