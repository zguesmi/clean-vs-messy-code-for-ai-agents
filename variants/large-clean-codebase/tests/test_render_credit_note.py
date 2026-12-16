from datetime import date
from decimal import Decimal

from conftest import DAY, make_customer
from invoicing import CustomerTier, Invoice, LineItem, credit_invoice, render_credit_note


def _note(customer, reason="damaged", number="INV-1"):
    invoice = Invoice(customer, issue_date=DAY, number=number)
    invoice.add(LineItem("Notebook", Decimal("2.50"), 2, sku="NB-01"))
    return credit_invoice(invoice, issue_date=date(2026, 3, 10), reason=reason)


def test_credit_note_text_has_header_rows_and_totals():
    text = render_credit_note(_note(make_customer(tax_exempt=True)))

    assert text == "\n".join(
        [
            "Credit note CN-INV-1-01",
            "Issued: 2026-03-10",
            "Credits invoice: INV-1",
            "Reason: damaged",
            "Bill to: Acme Ltd (C-1), DE",
            "",
            "Notebook                2 x 2.50        5.00",
            "",
            "Subtotal                                5.00",
            "Tax exempt",
            "Total                                   5.00",
        ]
    )


def test_credit_note_text_shows_tax_lines():
    text = render_credit_note(_note(make_customer())).splitlines()

    assert "Tax standard 19% on 5.00                0.95" in text
    assert text[-1] == "Total                                   5.95"


def test_credit_note_text_shows_the_tier_discount():
    text = render_credit_note(_note(make_customer(tier=CustomerTier.SILVER, tax_exempt=True))).splitlines()

    assert "Silver tier discount (5%)              -0.25" in text


def test_credit_note_text_skips_an_empty_reason():
    text = render_credit_note(_note(make_customer(), reason="")).splitlines()

    assert not any(line.startswith("Reason") for line in text)


def test_credit_note_text_skips_the_invoice_line_without_invoice_number():
    text = render_credit_note(_note(make_customer(), number="")).splitlines()

    assert text[0] == "Credit note CN-01"
    assert not any(line.startswith("Credits invoice") for line in text)
