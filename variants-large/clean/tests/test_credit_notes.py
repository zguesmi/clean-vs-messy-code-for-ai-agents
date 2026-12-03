from datetime import date
from decimal import Decimal

import pytest

from conftest import DAY, make_customer
from invoicing import (
    Coupon,
    CreditNote,
    CreditNoteError,
    CustomerTier,
    Invoice,
    InvoicingError,
    LineItem,
    TaxCategory,
    credit_invoice,
)

CREDIT_DAY = date(2026, 3, 10)


def _invoice(customer=None, number="INV-1", coupon=None) -> Invoice:
    invoice = Invoice(customer or make_customer(tax_exempt=True), issue_date=DAY, number=number)
    invoice.add(LineItem("Notebook", Decimal("2.50"), 2, sku="NB-01"))
    invoice.add(LineItem("Pen", Decimal("1.20"), 3, sku="PN-01"))
    if coupon:
        invoice.apply_coupon(coupon)
    return invoice


def _pens(quantity: int) -> LineItem:
    return LineItem("Pen", Decimal("1.20"), quantity, sku="PN-01")


def test_crediting_without_lines_credits_the_whole_invoice():
    invoice = _invoice()

    note = credit_invoice(invoice, issue_date=CREDIT_DAY, reason="Order cancelled")

    assert note.line_items == invoice.line_items
    assert note.total == invoice.total == Decimal("8.60")


def test_credit_note_keeps_its_fields():
    invoice = _invoice()

    note = credit_invoice(invoice, issue_date=CREDIT_DAY, reason="  Order cancelled ")

    assert isinstance(note, CreditNote)
    assert note.invoice_number == "INV-1"
    assert note.customer == invoice.customer
    assert note.issue_date == CREDIT_DAY
    assert note.reason == "Order cancelled"
    assert note.number == "CN-INV-1-01"


def test_credit_note_issue_date_defaults_to_today():
    assert credit_invoice(_invoice()).issue_date == date.today()


def test_credit_note_reason_defaults_to_empty():
    assert credit_invoice(_invoice()).reason == ""


def test_credit_note_numbers_count_up_per_invoice():
    invoice = _invoice()

    first = credit_invoice(invoice, [_pens(1)])
    second = credit_invoice(invoice, [_pens(1)])

    assert (first.number, second.number) == ("CN-INV-1-01", "CN-INV-1-02")


def test_credit_note_for_an_invoice_without_number_has_a_plain_prefix():
    note = credit_invoice(_invoice(number=""))

    assert note.number == "CN-01"
    assert note.invoice_number == ""


def test_crediting_some_lines_credits_only_those_lines():
    note = credit_invoice(_invoice(), [_pens(2)])

    assert note.line_items == (_pens(2),)
    assert note.total == Decimal("2.40")


def test_credit_note_of_a_taxed_invoice_charges_tax_back():
    # 1 pen: 1.20 + 19% (0.228 rounds to 0.23)
    note = credit_invoice(_invoice(make_customer()), [_pens(1)])

    assert note.totals.subtotal == Decimal("1.20")
    assert note.totals.tax == Decimal("0.23")
    assert note.total == Decimal("1.43")


def test_credit_note_of_the_whole_taxed_invoice_matches_the_invoice():
    invoice = _invoice(make_customer())

    note = credit_invoice(invoice)

    assert note.totals == invoice.totals


def test_credit_note_gives_the_tier_discount_back_too():
    invoice = _invoice(make_customer(tier=CustomerTier.GOLD, tax_exempt=True))

    note = credit_invoice(invoice, [_pens(2)])

    assert note.totals.tier_discount == Decimal("0.24")
    assert note.total == Decimal("2.16")


def test_crediting_the_whole_invoice_carries_its_coupon():
    invoice = _invoice(coupon=Coupon("SAVE", amount_off=Decimal("1.00")))

    note = credit_invoice(invoice)

    assert note.coupon == invoice.coupon
    assert note.total == invoice.total == Decimal("7.60")


def test_crediting_some_lines_does_not_carry_the_coupon():
    invoice = _invoice(coupon=Coupon("SAVE", amount_off=Decimal("1.00")))

    note = credit_invoice(invoice, [_pens(1)])

    assert note.coupon is None
    assert note.total == Decimal("1.20")


def test_the_invoice_remembers_its_credit_notes():
    invoice = _invoice()

    note = credit_invoice(invoice, [_pens(1)])

    assert invoice.credit_notes == (note,)


def test_two_notes_cannot_credit_more_units_than_the_invoice_has():
    invoice = _invoice()
    credit_invoice(invoice, [_pens(2)])

    with pytest.raises(CreditNoteError, match="only 1 left"):
        credit_invoice(invoice, [_pens(2)])


def test_one_note_cannot_credit_more_units_than_the_invoice_has():
    with pytest.raises(CreditNoteError):
        credit_invoice(_invoice(), [_pens(4)])


def test_a_failed_credit_leaves_no_trace_on_the_invoice():
    invoice = _invoice()

    with pytest.raises(CreditNoteError):
        credit_invoice(invoice, [_pens(4)])

    assert invoice.credit_notes == ()


def test_a_line_that_is_not_on_the_invoice_cannot_be_credited():
    with pytest.raises(CreditNoteError, match="Stapler"):
        credit_invoice(_invoice(), [LineItem("Stapler", Decimal("8.00"), 1)])


def test_a_line_with_another_price_is_not_the_invoice_line():
    with pytest.raises(CreditNoteError):
        credit_invoice(_invoice(), [LineItem("Pen", Decimal("1.00"), 1, sku="PN-01")])


def test_crediting_without_lines_takes_what_earlier_notes_left():
    invoice = _invoice()
    credit_invoice(invoice, [_pens(2)])

    rest = credit_invoice(invoice)

    assert sorted(item.description for item in rest.line_items) == ["Notebook", "Pen"]
    assert sum(item.quantity for item in rest.line_items) == 3
    assert rest.coupon is None


def test_a_fully_credited_invoice_has_nothing_left_to_credit():
    invoice = _invoice()
    credit_invoice(invoice)

    with pytest.raises(CreditNoteError, match="nothing left"):
        credit_invoice(invoice)


def test_an_invoice_without_lines_cannot_be_credited():
    with pytest.raises(CreditNoteError):
        credit_invoice(Invoice(issue_date=DAY, number="INV-9"))


def test_credit_notes_may_not_add_up_to_more_than_the_invoice_total():
    # the coupon makes the lines worth more than the invoice total
    invoice = _invoice(coupon=Coupon("HALF", percent_off=Decimal("50")))
    credit_invoice(invoice, [_pens(3)])

    with pytest.raises(CreditNoteError, match="more than its total"):
        credit_invoice(invoice, [LineItem("Notebook", Decimal("2.50"), 2, sku="NB-01")])


def test_credit_note_error_is_an_invoicing_error():
    assert issubclass(CreditNoteError, InvoicingError)


def test_credit_note_for_a_zero_rated_line_has_no_tax():
    invoice = Invoice(make_customer(), issue_date=DAY, number="INV-2")
    invoice.add(LineItem("Stamp", Decimal("3.00"), 2, TaxCategory.ZERO, "ST-01"))

    note = credit_invoice(invoice)

    assert note.totals.tax_lines == ()
    assert note.total == Decimal("6.00")


def test_credit_note_for_an_invoice_without_customer_has_no_tax():
    invoice = Invoice(issue_date=DAY, number="INV-3")
    invoice.add(LineItem("Pen", Decimal("1.20"), 1))

    note = credit_invoice(invoice)

    assert note.customer is None
    assert note.total == Decimal("1.20")


def test_credit_note_needs_at_least_one_line():
    with pytest.raises(CreditNoteError):
        CreditNote(None, "CN-1", [])
