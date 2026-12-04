import json
from datetime import date
from decimal import Decimal

import pytest

from conftest import make_customer
from invoicing import (
    Address,
    Coupon,
    CreditNote,
    CreditReason,
    Customer,
    CustomerTier,
    Invoice,
    InvoiceStatus,
    LineItem,
    PaymentTerms,
    Payment,
    PaymentMethod,
    TaxCategory,
)

CUSTOMER = Customer(
    "C-1", "Acme Ltd", Address("DE", "by", "Hauptstr. 1", "Munich", "80331"), CustomerTier.GOLD, False, Decimal("2500.00"), "a@acme.example", "DE123456789"
)


def _invoice():
    invoice = Invoice(CUSTOMER, issue_date=date(2026, 3, 2), number="INV-1", terms=PaymentTerms.parse("2/10 net 30"), purchase_order="PO-1", notes="Hi")
    invoice.add(LineItem("Chair", Decimal("100.00"), 2, sku="CH-01", weight_grams=500))
    invoice.add(LineItem("Book", Decimal("20.00"), 1, TaxCategory.REDUCED))
    invoice.apply_coupon(Coupon("TEN", percent_off=Decimal("10"), minimum_subtotal=Decimal("50.00")))
    return invoice


def test_line_item_round_trip():
    line = LineItem("Chair", Decimal("100.00"), 2, TaxCategory.REDUCED, "CH-01", 500)

    assert LineItem.from_dict(line.to_dict()) == line


def test_line_item_dict_has_only_plain_values():
    data = LineItem("Chair", Decimal("100.00"), 2).to_dict()

    assert data == {"description": "Chair", "unit_price": "100.00", "quantity": 2, "tax_category": "standard", "sku": "", "weight_grams": 0}


@pytest.mark.parametrize("data", [{}, {"description": "A", "unit_price": "1"}, {"description": "A", "unit_price": "1", "quantity": "two"}, {"description": "A", "unit_price": "1", "quantity": True}])
def test_bad_line_dicts_are_rejected(data):
    with pytest.raises(ValueError):
        LineItem.from_dict(data)


def test_line_dict_may_leave_out_defaults_and_use_text_numbers():
    assert LineItem.from_dict({"description": "A", "unit_price": "1.50", "quantity": "3"}) == LineItem("A", Decimal("1.50"), 3)


def test_customer_round_trip():
    assert Customer.from_dict(CUSTOMER.to_dict()) == CUSTOMER
    assert Customer.from_dict(make_customer().to_dict()) == make_customer()


@pytest.mark.parametrize("data", [{"name": "A", "address": {"country": "DE"}}, {"customer_id": "C", "address": {"country": "DE"}}, {"customer_id": "C", "name": "A"}, {"customer_id": "C", "name": "A", "address": {}}])
def test_bad_customer_dicts_are_rejected(data):
    with pytest.raises(ValueError):
        Customer.from_dict(data)


def test_payment_round_trip():
    payment = Payment("C-1", Decimal("12.50"), date(2026, 3, 20), reference="B-1", method=PaymentMethod.CARD, invoice_number="INV-1")

    assert Payment.from_dict(payment.to_dict()) == payment


def test_bad_payment_dict_is_rejected():
    with pytest.raises(ValueError, match="missing amount"):
        Payment.from_dict({"customer_id": "C-1", "received_on": "2026-03-20"})


def test_invoice_round_trip_keeps_everything_that_matters():
    invoice = _invoice()

    copy = Invoice.from_dict(invoice.to_dict())

    assert copy.number == invoice.number and copy.issue_date == invoice.issue_date
    assert copy.customer == invoice.customer
    assert copy.line_items == invoice.line_items
    assert copy.terms == invoice.terms
    assert (copy.purchase_order, copy.notes) == ("PO-1", "Hi")
    assert copy.totals == invoice.totals
    assert copy.coupon.describe() == invoice.coupon.describe()


def test_invoice_status_survives_the_round_trip():
    issued = _invoice()
    issued.finalize()
    voided = _invoice()
    voided.finalize()
    voided.void("Billed twice")

    assert Invoice.from_dict(issued.to_dict()).status is InvoiceStatus.ISSUED
    restored = Invoice.from_dict(voided.to_dict())
    assert (restored.status, restored.void_reason) == (InvoiceStatus.VOID, "Billed twice")


def test_invoice_without_customer_round_trips():
    invoice = Invoice(issue_date=date(2026, 3, 2))
    invoice.add(LineItem("Chair", Decimal("10.00"), 1))

    assert Invoice.from_dict(invoice.to_dict()).customer is None


def test_invoice_json_round_trip():
    invoice = _invoice()

    text = invoice.to_json()

    assert json.loads(text)["lines"][0]["unit_price"] == "100.00"
    assert text.splitlines()[1].startswith('  "coupon"')
    assert Invoice.from_json(text).total == invoice.total


@pytest.mark.parametrize("text", ["", "{", "[1, 2]"])
def test_bad_invoice_json_is_a_value_error(text):
    with pytest.raises(ValueError):
        Invoice.from_json(text)


def test_invoice_dict_needs_an_issue_date():
    with pytest.raises(ValueError, match="issue_date"):
        Invoice.from_dict({"lines": []})


def test_credit_note_round_trip():
    note = CreditNote(
        CUSTOMER, "CN-1", [LineItem("Chair", Decimal("100.00"), 1, sku="CH-01")], invoice_number="INV-1",
        issue_date=date(2026, 3, 9), reason="Damaged", reason_code=CreditReason.DAMAGED,
    )

    copy = CreditNote.from_dict(note.to_dict())

    assert (copy.number, copy.invoice_number, copy.issue_date, copy.reason, copy.reason_code) == ("CN-1", "INV-1", date(2026, 3, 9), "Damaged", CreditReason.DAMAGED)
    assert copy.customer == CUSTOMER and copy.line_items == note.line_items and copy.total == note.total


def test_bad_credit_note_dict_is_rejected():
    with pytest.raises(ValueError):
        CreditNote.from_dict({"lines": []})
