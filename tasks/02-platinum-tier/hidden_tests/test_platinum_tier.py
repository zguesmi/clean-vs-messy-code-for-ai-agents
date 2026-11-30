from datetime import date
from decimal import Decimal

from invoicing import Address, Coupon, Customer, CustomerTier, Invoice, LineItem, render_invoice

ISSUED = date(2026, 3, 2)


def _platinum_invoice(tax_exempt=False):
    customer = Customer("C-1", "Acme Ltd", Address("DE"), tier=CustomerTier.PLATINUM, tax_exempt=tax_exempt)
    invoice = Invoice(customer, issue_date=ISSUED, number="INV-9")
    invoice.add(LineItem("Chair", unit_price=Decimal("100.00"), quantity=1))
    return invoice


def test_platinum_customer_gets_fifteen_percent_off_the_subtotal():
    invoice = _platinum_invoice(tax_exempt=True)

    assert invoice.totals.tier_discount == Decimal("15.00")
    assert invoice.total == Decimal("85.00")


def test_platinum_discount_comes_before_coupon_and_tax():
    # 100.00 - 15% = 85.00, - 10% = 76.50, + 19% = 91.04 (14.535 rounds up)
    invoice = _platinum_invoice()
    invoice.apply_coupon(Coupon("SAVE10", percent_off=Decimal("10")))

    totals = invoice.totals
    assert totals.tier_discount == Decimal("15.00")
    assert totals.coupon_discount == Decimal("8.50")
    assert totals.tax == Decimal("14.54")
    assert totals.total == Decimal("91.04")


def test_platinum_customer_has_ninety_days_to_pay():
    invoice = _platinum_invoice()

    assert invoice.payment_terms_days == 90
    assert invoice.due_date == date(2026, 5, 31)


def test_printed_invoice_shows_the_platinum_discount():
    lines = render_invoice(_platinum_invoice(tax_exempt=True)).splitlines()

    assert "Due: 2026-05-31" in lines
    assert "Platinum tier discount (15%)          -15.00" in lines
