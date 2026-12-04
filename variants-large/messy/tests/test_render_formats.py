from datetime import date
from decimal import Decimal

from conftest import make_customer
from invoicing import Invoice, LineItem, render_invoice_html, render_invoice_markdown


def _invoice():
    invoice = Invoice(make_customer("C-1", "Acme <Ltd>"), issue_date=date(2026, 3, 2), number="INV-1")
    invoice.add(LineItem("Chair *deluxe* & more", Decimal("100.00"), 2))
    return invoice


def test_markdown_has_heading_table_and_totals():
    text = render_invoice_markdown(_invoice())

    assert text.startswith("# Invoice INV\\-1\n\nIssued: 2026-03-02  \nDue: 2026-04-01  \nBill to: Acme \\<Ltd\\> (C\\-1)")
    assert "| Chair \\*deluxe\\* & more | 2 | 100.00 | 200.00 |" in text
    assert "|---|---:|---:|---:|" in text
    assert "- Tax standard 19%: 38.00" in text
    assert text.endswith("- **Total: 238.00**")


def test_markdown_of_an_empty_invoice_without_customer():
    text = render_invoice_markdown(Invoice(issue_date=date(2026, 3, 2)))

    assert text.startswith("# Invoice\n")
    assert "Bill to" not in text
    assert text.endswith("- **Total: 0.00**")


def test_markdown_shows_discounts():
    from invoicing import Coupon

    invoice = _invoice()
    invoice.apply_coupon(Coupon("TEN", percent_off=Decimal("10")))

    assert "- Discounts: -20.00" in render_invoice_markdown(invoice)


def test_html_escapes_text_and_has_a_total_row():
    text = render_invoice_html(_invoice())

    assert text.startswith("<!DOCTYPE html>")
    assert "<title>Invoice INV-1</title>" in text
    assert "Bill to: Acme &lt;Ltd&gt; (C-1)" in text
    assert "<td>Chair *deluxe* &amp; more</td>" in text
    assert '<th colspan="3">Total</th><td class="num">238.00</td>' in text


def test_html_of_an_invoice_without_customer_has_no_bill_to():
    assert "Bill to" not in render_invoice_html(Invoice(issue_date=date(2026, 3, 2)))
