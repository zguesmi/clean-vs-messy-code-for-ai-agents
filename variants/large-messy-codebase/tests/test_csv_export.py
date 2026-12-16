from datetime import date
from decimal import Decimal

import pytest

from invoicing import Ledger, aging_report, customer_statement, report_to_csv, revenue_report, tax_report
from ledger_helpers import ACME, BETA, ledger_with, make_invoice

START = date(2026, 3, 1)
END = date(2026, 3, 31)


def test_aging_report_has_a_header_one_row_per_customer_and_a_total():
    ledger = ledger_with(make_invoice("INV-1", "100.00", ACME), make_invoice("INV-2", "50.00", BETA))

    text = report_to_csv(aging_report(ledger, date(2026, 3, 10)))

    assert text.splitlines() == [
        "customer_id,customer_name,current,days_1_30,days_31_60,days_61_90,over_90,total",
        "C-1,Acme Ltd,100.00,0.00,0.00,0.00,0.00,100.00",
        "C-2,Beta GmbH,50.00,0.00,0.00,0.00,0.00,50.00",
        "TOTAL,,150.00,0.00,0.00,0.00,0.00,150.00",
    ]


def test_names_with_commas_are_quoted():
    from conftest import make_customer
    from invoicing import Invoice, LineItem

    customer = make_customer("C-5", "Smith, Jones & Co", tax_exempt=True)
    invoice = Invoice(customer, issue_date=date(2026, 3, 2), number="INV-5")
    invoice.add(LineItem("Chair", Decimal("10.00"), 1))

    text = report_to_csv(aging_report(ledger_with(invoice), date(2026, 3, 10)))

    assert '"Smith, Jones & Co"' in text


def test_revenue_report_rows_per_category_and_a_total():
    text = report_to_csv(revenue_report(ledger_with(make_invoice()), START, END))

    assert text.splitlines() == [
        "category,invoiced,credited,net",
        "standard,100.00,0.00,100.00",
        "TOTAL,100.00,0.00,100.00",
    ]


def test_tax_report_rows():
    from conftest import make_customer
    from invoicing import Invoice, LineItem

    invoice = Invoice(make_customer("C-9", "Berlin", country="DE"), issue_date=date(2026, 3, 2), number="INV-9")
    invoice.add(LineItem("Chair", Decimal("100.00"), 1))

    text = report_to_csv(tax_report(ledger_with(invoice), START, END))

    assert text.splitlines() == [
        "jurisdiction,category,rate,taxable_amount,tax",
        "DE,standard,0.19,100.00,19.00",
        "TOTAL,,,100.00,19.00",
    ]


def test_statement_rows_start_with_the_opening_balance():
    text = report_to_csv(customer_statement(ledger_with(make_invoice()), "C-1", START, END))

    assert text.splitlines() == [
        "date,kind,reference,amount,balance",
        ",opening balance,,,0.00",
        "2026-03-02,invoice,INV-1,100.00,100.00",
        ",closing balance,,,100.00",
    ]


def test_empty_aging_report_has_header_and_total_only():
    lines = report_to_csv(aging_report(Ledger(), START)).splitlines()

    assert len(lines) == 2


def test_unknown_report_is_a_type_error():
    with pytest.raises(TypeError):
        report_to_csv("not a report")
