from datetime import date
from decimal import Decimal

from invoicing import Address, Coupon, Customer, CustomerTier, Invoice, LineItem, TaxCategory

ISSUED = date(2026, 3, 2)


def _invoice(tier, *lines):
    invoice = Invoice(Customer("C-1", "Acme Ltd", Address("DE"), tier=tier), issue_date=ISSUED)
    for line in lines:
        invoice.add(line)
    return invoice


def _line(price, category=TaxCategory.STANDARD):
    return LineItem("Item", unit_price=Decimal(price), quantity=1, tax_category=category)


def test_tier_discount_is_shared_with_zero_rated_goods():
    # subtotal 100.00, gold 10% = 10.00, net 90.00
    # standard share 90.00 * 50 / 100 = 45.00 -> 19% = 8.55
    invoice = _invoice(CustomerTier.GOLD, _line("50.00"), _line("50.00", TaxCategory.ZERO))

    totals = invoice.totals
    assert [(line.category, line.taxable_amount, line.tax) for line in totals.tax_lines] == [
        (TaxCategory.STANDARD, Decimal("45.00"), Decimal("8.55")),
    ]
    assert totals.total == Decimal("98.55")


def test_coupon_is_shared_over_every_tax_category():
    # subtotal 40.00, coupon 8.00, net 32.00
    # standard 32 * 10/40 = 8.00 -> 1.52, reduced 32 * 20/40 = 16.00 -> 1.12, zero rated 8.00
    invoice = _invoice(
        CustomerTier.STANDARD,
        _line("10.00"),
        _line("20.00", TaxCategory.REDUCED),
        _line("10.00", TaxCategory.ZERO),
    )
    invoice.apply_coupon(Coupon("EIGHTOFF", amount_off=Decimal("8.00")))

    totals = invoice.totals
    assert [(line.category, line.taxable_amount, line.tax) for line in totals.tax_lines] == [
        (TaxCategory.STANDARD, Decimal("8.00"), Decimal("1.52")),
        (TaxCategory.REDUCED, Decimal("16.00"), Decimal("1.12")),
    ]
    assert totals.tax == Decimal("2.64")
    assert totals.total == Decimal("34.64")


def test_large_coupon_on_mostly_zero_rated_invoice_never_gives_negative_tax():
    # subtotal 110.00, coupon 55.00, net 55.00
    # standard share 55 * 10/110 = 5.00 -> 19% = 0.95
    invoice = _invoice(CustomerTier.STANDARD, _line("10.00"), _line("100.00", TaxCategory.ZERO))
    invoice.apply_coupon(Coupon("HALF", amount_off=Decimal("55.00")))

    assert invoice.tax == Decimal("0.95")
    assert invoice.total == Decimal("55.95")
