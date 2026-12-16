from datetime import date
from decimal import Decimal

import pytest

from conftest import make_customer
from invoicing import (
    Invoice,
    InvoiceError,
    InvoiceStatus,
    Ledger,
    LineItem,
    PaymentError,
    Product,
    credit_invoice,
)

DAY = date(2026, 3, 2)


def _invoice(number="INV-1", with_line=True):
    invoice = Invoice(make_customer(tax_exempt=True), issue_date=DAY, number=number)
    if with_line:
        invoice.add(LineItem("Chair", Decimal("100.00"), 1, sku="CH-01"))
    return invoice


def test_new_invoice_is_a_draft():
    assert _invoice().status is InvoiceStatus.DRAFT


def test_finalize_issues_the_invoice():
    invoice = _invoice()

    invoice.finalize()

    assert invoice.status is InvoiceStatus.ISSUED


def test_finalize_needs_a_number():
    with pytest.raises(InvoiceError, match="number"):
        _invoice(number="").finalize()


def test_finalize_needs_a_line():
    with pytest.raises(InvoiceError, match="line"):
        _invoice(with_line=False).finalize()


def test_finalize_twice_is_an_error():
    invoice = _invoice()
    invoice.finalize()

    with pytest.raises(InvoiceError):
        invoice.finalize()


def test_an_issued_invoice_cannot_change():
    invoice = _invoice()
    line = invoice.line_items[0]
    invoice.finalize()

    with pytest.raises(InvoiceError):
        invoice.add(LineItem("Desk", Decimal("5.00"), 1))
    with pytest.raises(InvoiceError):
        invoice.add_product(Product("PN-01", "Pen", Decimal("1.20")), 1)
    with pytest.raises(InvoiceError):
        invoice.remove(line)
    with pytest.raises(InvoiceError):
        invoice.merge_duplicate_lines()


def test_an_issued_invoice_keeps_its_total():
    invoice = _invoice()
    invoice.finalize()

    assert invoice.total == Decimal("100.00")


def test_void_cancels_an_issued_invoice_and_keeps_the_reason():
    invoice = _invoice()
    invoice.finalize()

    invoice.void("  Billed twice ")

    assert invoice.status is InvoiceStatus.VOID
    assert invoice.void_reason == "Billed twice"


def test_a_draft_cannot_be_voided():
    with pytest.raises(InvoiceError):
        _invoice().void("Mistake")


def test_void_needs_a_reason():
    invoice = _invoice()
    invoice.finalize()

    with pytest.raises(InvoiceError, match="reason"):
        invoice.void("  ")


def test_an_invoice_with_a_credit_note_cannot_be_voided():
    invoice = _invoice()
    invoice.finalize()
    credit_invoice(invoice)

    with pytest.raises(InvoiceError, match="credit notes"):
        invoice.void("Mistake")


def test_a_void_invoice_cannot_be_credited():
    invoice = _invoice()
    invoice.finalize()
    invoice.void("Mistake")

    with pytest.raises(InvoiceError):
        credit_invoice(invoice)


def test_a_void_invoice_cannot_enter_the_ledger():
    invoice = _invoice()
    invoice.finalize()
    invoice.void("Mistake")

    with pytest.raises(PaymentError, match="void"):
        Ledger().record_invoice(invoice)


def test_a_void_invoice_has_no_reason_before_voiding():
    assert _invoice().void_reason == ""


def test_coupons_cannot_change_on_an_issued_invoice():
    from invoicing import Coupon

    invoice = _invoice()
    invoice.finalize()

    with pytest.raises(InvoiceError):
        invoice.apply_coupon(Coupon("SAVE", percent_off=Decimal("5")))
    with pytest.raises(InvoiceError):
        invoice.remove_coupon()


def test_merge_duplicate_lines_adds_equal_lines():
    invoice = Invoice(issue_date=DAY)
    invoice.add(LineItem("Pen", Decimal("1.20"), 2, sku="PN-01"))
    invoice.add(LineItem("Chair", Decimal("100.00"), 1, sku="CH-01"))
    invoice.add(LineItem("Pen", Decimal("1.20"), 3, sku="PN-01"))

    invoice.merge_duplicate_lines()

    assert invoice.line_items == (
        LineItem("Pen", Decimal("1.20"), 5, sku="PN-01"),
        LineItem("Chair", Decimal("100.00"), 1, sku="CH-01"),
    )


def test_merge_keeps_lines_that_differ_in_price():
    invoice = Invoice(issue_date=DAY)
    invoice.add(LineItem("Pen", Decimal("1.20"), 2, sku="PN-01"))
    invoice.add(LineItem("Pen", Decimal("1.00"), 2, sku="PN-01"))

    invoice.merge_duplicate_lines()

    assert len(invoice.line_items) == 2


def test_merging_does_not_change_the_total():
    invoice = Invoice(issue_date=DAY)
    invoice.add(LineItem("Pen", Decimal("1.20"), 2))
    invoice.add(LineItem("Pen", Decimal("1.20"), 3))
    before = invoice.total

    invoice.merge_duplicate_lines()

    assert invoice.total == before


def test_total_weight_adds_the_weight_of_all_units():
    invoice = Invoice(issue_date=DAY)
    invoice.add(LineItem("Pen", Decimal("1.20"), 3, weight_grams=20))
    invoice.add(LineItem("Chair", Decimal("100.00"), 1, weight_grams=7000))
    invoice.add(LineItem("Service", Decimal("50.00"), 1))

    assert invoice.total_weight_grams == 7060
