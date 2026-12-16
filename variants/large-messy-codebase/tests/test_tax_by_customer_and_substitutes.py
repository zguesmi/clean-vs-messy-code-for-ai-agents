from datetime import date
from decimal import Decimal

import pytest

from conftest import make_customer
from invoicing import (
    Catalog,
    CreditNote,
    Invoice,
    LineItem,
    Product,
    TaxCategory,
    UnknownProductError,
    reminder_calendar,
    tax_by_customer,
)
from ledger_helpers import ledger_with, make_invoice

MARCH = (date(2026, 3, 1), date(2026, 3, 31))


def test_tax_by_customer_sums_net_and_tax_and_takes_credit_notes_off():
    berlin = make_customer("C-1", "Berlin")
    invoice = Invoice(berlin, issue_date=date(2026, 3, 2), number="INV-1")
    invoice.add(LineItem("Chair", Decimal("100.00"), 1))
    ledger = ledger_with(invoice, make_invoice("INV-2", "40.00", make_customer("C-2", "Exempt", tax_exempt=True)))
    ledger.record_credit_note(CreditNote(berlin, "CN-1", [LineItem("Chair", Decimal("50.00"), 1)], invoice_number="INV-1", issue_date=date(2026, 3, 9)))

    rows = tax_by_customer(ledger, *MARCH)

    assert [(r.customer_id, r.net, r.tax, r.total) for r in rows] == [
        ("C-1", Decimal("50.00"), Decimal("9.50"), Decimal("59.50")),
        ("C-2", Decimal("40.00"), Decimal("0.00"), Decimal("40.00")),
    ]


def test_customers_whose_sales_net_to_zero_are_left_out():
    customer = make_customer("C-1", "A", tax_exempt=True)
    ledger = ledger_with(make_invoice("INV-1", "10.00", customer))
    ledger.record_credit_note(CreditNote(customer, "CN-1", [LineItem("Chair", Decimal("10.00"), 1)], invoice_number="INV-1", issue_date=date(2026, 3, 9)))

    assert tax_by_customer(ledger, *MARCH) == ()


def test_substitutes_are_close_in_price_and_in_the_same_family_and_category():
    catalog = Catalog(
        [
            Product("NB-01", "Notebook A5", Decimal("10.00")),
            Product("NB-02", "Notebook A5 ruled", Decimal("11.00")),
            Product("NB-03", "Notebook A4", Decimal("12.50")),
            Product("NB-04", "Notebook A3", Decimal("13.00")),
            Product("NB-05", "Notebook book", Decimal("10.50"), TaxCategory.REDUCED),
            Product("NB-06", "Notebook old", Decimal("10.20")),
            Product("PN-01", "Pen", Decimal("10.10")),
        ]
    )
    catalog.discontinue("NB-06")

    assert [p.sku for p in catalog.substitutes("nb-01")] == ["NB-02", "NB-03"]
    assert [p.sku for p in catalog.substitutes("NB-01", Decimal("50"))] == ["NB-02", "NB-03", "NB-04"]
    assert catalog.substitutes("PN-01") == ()
    with pytest.raises(UnknownProductError):
        catalog.substitutes("XX-01")


def test_invoice_subtotals_by_category():
    invoice = Invoice(issue_date=date(2026, 3, 2))
    invoice.add(LineItem("Book", Decimal("20.00"), 2, TaxCategory.REDUCED))
    invoice.add(LineItem("Chair", Decimal("100.00"), 1))
    invoice.add(LineItem("Chair", Decimal("50.00"), 1))

    assert invoice.subtotals_by_category() == {TaxCategory.STANDARD: Decimal("150.00"), TaxCategory.REDUCED: Decimal("40.00")}


def test_reminder_calendar_shows_every_level_with_fee_and_channel():
    steps = reminder_calendar(make_invoice("INV-1"))

    assert [(s.level, s.starts_on, s.channel) for s in steps] == [
        (1, date(2026, 4, 2), "email"),
        (2, date(2026, 4, 16), "letter"),
        (3, date(2026, 5, 1), "registered letter"),
    ]
    assert steps[0].fee == Decimal("0.00") and steps[0].fee < steps[1].fee < steps[2].fee
