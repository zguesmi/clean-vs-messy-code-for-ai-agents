from datetime import date
from decimal import Decimal

from invoicing import (
    Address,
    Customer,
    CustomerTier,
    Invoice,
    LineItem,
    Order,
    Plan,
    Subscription,
    TaxCategory,
    credit_invoice,
)

ISSUED = date(2026, 3, 2)

# 1.50 at 19% is 0.285, a tie that rounds down to the even 0.28.
# 2.50 at 7% is 0.175, a tie that rounds up to the even 0.18.
EXPECTED_TAX_LINES = [
    (TaxCategory.STANDARD, Decimal("1.50"), Decimal("0.28")),
    (TaxCategory.REDUCED, Decimal("2.50"), Decimal("0.18")),
]


def _customer():
    return Customer("C-1", "Acme Ltd", Address("DE"), CustomerTier.STANDARD)


def _cable():
    return LineItem("Cable", unit_price=Decimal("1.50"), quantity=1, tax_category=TaxCategory.STANDARD)


def _book():
    return LineItem("Book", unit_price=Decimal("2.50"), quantity=1, tax_category=TaxCategory.REDUCED)


def _tax_lines(totals):
    return [(line.category, line.taxable_amount, line.tax) for line in totals.tax_lines]


def test_invoice_tax_rounds_ties_to_even():
    invoice = Invoice(_customer(), issue_date=ISSUED, number="INV-1")
    invoice.add(_cable())
    invoice.add(_book())

    totals = invoice.totals
    assert _tax_lines(totals) == EXPECTED_TAX_LINES
    assert totals.total == Decimal("4.46")


def test_credit_note_tax_rounds_ties_to_even():
    # Credit only part of the invoice. If the invoice rounds the new way and the
    # credit note the old way, the credit stays below the invoice total and
    # credit_invoice raises no error, so only this test sees the credit note.
    cable, book = _cable(), _book()
    invoice = Invoice(_customer(), issue_date=ISSUED, number="INV-2")
    invoice.add(cable)
    invoice.add(book)
    invoice.add(LineItem("Desk", unit_price=Decimal("100.00"), quantity=1))

    note = credit_invoice(invoice, [cable, book], issue_date=date(2026, 3, 3))

    totals = note.totals
    assert _tax_lines(totals) == EXPECTED_TAX_LINES
    assert totals.total == Decimal("4.46")


def test_order_tax_rounds_ties_to_even():
    order = Order(_customer(), order_date=ISSUED, number="O-1")
    order.add(_cable())
    order.add(_book())

    totals = order.totals
    assert _tax_lines(totals) == EXPECTED_TAX_LINES
    assert totals.total == Decimal("4.46")


def test_renewal_preview_tax_rounds_ties_to_even():
    start, renewal = date(2026, 2, 1), date(2026, 3, 1)
    standard = Subscription(_customer(), Plan("BASIC", "Basic", Decimal("1.50")), start)
    reduced = Subscription(
        _customer(), Plan("READER", "Reader", Decimal("2.50"), tax_category=TaxCategory.REDUCED), start
    )

    previews = [standard.preview_renewal(renewal), reduced.preview_renewal(renewal)]

    assert [_tax_lines(preview) for preview in previews] == [[line] for line in EXPECTED_TAX_LINES]
    assert [preview.total for preview in previews] == [Decimal("1.78"), Decimal("2.68")]
