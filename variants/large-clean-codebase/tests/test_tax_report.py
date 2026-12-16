from datetime import date
from decimal import Decimal

import pytest

from conftest import make_customer
from invoicing import CreditNote, Invoice, Ledger, LineItem, TaxCategory, tax_report
from ledger_helpers import ACME, ledger_with

START = date(2026, 3, 1)
END = date(2026, 3, 31)
BERLIN = make_customer("C-DE", "Berlin GmbH", country="DE")
PARIS = make_customer("C-FR", "Paris SA", country="FR")
CALIFORNIA = make_customer("C-CA", "Cal Inc", country="US", region="CA")


def _invoice(number, customer, amount="100.00", category=TaxCategory.STANDARD, day=date(2026, 3, 5)):
    invoice = Invoice(customer, issue_date=day, number=number)
    invoice.add(LineItem("Chair", Decimal(amount), 1, category))
    return invoice


def test_empty_ledger_has_no_tax():
    report = tax_report(Ledger(), START, END)

    assert report.rows == ()
    assert report.total_tax == Decimal("0.00")
    assert report.total_taxable == Decimal("0.00")


def test_period_must_not_end_before_it_starts():
    with pytest.raises(ValueError):
        tax_report(Ledger(), END, START)


def test_one_row_for_one_jurisdiction_and_category():
    (row,) = tax_report(ledger_with(_invoice("INV-1", BERLIN)), START, END).rows

    assert (row.jurisdiction, row.category, row.rate) == ("DE", TaxCategory.STANDARD, Decimal("0.19"))
    assert (row.taxable_amount, row.tax) == (Decimal("100.00"), Decimal("19.00"))


def test_invoices_of_one_jurisdiction_share_a_row():
    ledger = ledger_with(_invoice("INV-1", BERLIN), _invoice("INV-2", BERLIN, "50.00"))

    (row,) = tax_report(ledger, START, END).rows

    assert row.taxable_amount == Decimal("150.00")
    assert row.tax == Decimal("28.50")


def test_rows_are_sorted_by_jurisdiction_then_category():
    ledger = ledger_with(
        _invoice("INV-1", PARIS),
        _invoice("INV-2", BERLIN, category=TaxCategory.REDUCED),
        _invoice("INV-3", BERLIN),
    )

    rows = tax_report(ledger, START, END).rows

    assert [(row.jurisdiction, row.category) for row in rows] == [
        ("DE", TaxCategory.STANDARD),
        ("DE", TaxCategory.REDUCED),
        ("FR", TaxCategory.STANDARD),
    ]


def test_region_rates_get_their_own_jurisdiction():
    (row,) = tax_report(ledger_with(_invoice("INV-1", CALIFORNIA)), START, END).rows

    assert row.jurisdiction == "US-CA"
    assert row.tax == Decimal("7.25")


def test_zero_rated_goods_have_no_row():
    ledger = ledger_with(_invoice("INV-1", BERLIN, category=TaxCategory.ZERO))

    report = tax_report(ledger, START, END)

    assert report.rows == ()
    assert report.zero_rated_net == Decimal("100.00")


def test_tax_exempt_customers_add_to_the_exempt_net():
    report = tax_report(ledger_with(_invoice("INV-1", ACME, "70.00")), START, END)

    assert report.rows == ()
    assert report.exempt_net == Decimal("70.00")


def test_credit_notes_take_tax_back():
    ledger = ledger_with(_invoice("INV-1", BERLIN))
    note = CreditNote(BERLIN, "CN-1", [LineItem("Chair", Decimal("40.00"), 1)], invoice_number="INV-1", issue_date=date(2026, 3, 9))
    ledger.record_credit_note(note)

    (row,) = tax_report(ledger, START, END).rows

    assert row.taxable_amount == Decimal("60.00")
    assert row.tax == Decimal("11.40")


def test_documents_outside_the_period_are_left_out():
    ledger = ledger_with(_invoice("INV-1", BERLIN, day=date(2026, 4, 1)), _invoice("INV-2", BERLIN, day=date(2026, 2, 28)))

    assert tax_report(ledger, START, END).rows == ()


def test_totals_add_up_the_rows():
    ledger = ledger_with(_invoice("INV-1", BERLIN), _invoice("INV-2", PARIS, "200.00"))

    report = tax_report(ledger, START, END)

    assert report.total_taxable == Decimal("300.00")
    assert report.total_tax == Decimal("59.00")
