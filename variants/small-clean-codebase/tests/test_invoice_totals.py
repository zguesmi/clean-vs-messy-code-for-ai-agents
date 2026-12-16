from datetime import date
from decimal import Decimal

import pytest

from invoicing import (
    Address,
    Coupon,
    Customer,
    CustomerTier,
    Invoice,
    LineItem,
    TaxCategory,
    TaxRates,
    TaxTable,
    UnknownJurisdictionError,
)

ISSUED = date(2026, 3, 2)


def _customer(tier=CustomerTier.STANDARD, address=Address("DE"), tax_exempt=False) -> Customer:
    return Customer("C-1", "Acme Ltd", address, tier=tier, tax_exempt=tax_exempt)


def _line(price: str, quantity: int = 1, category=TaxCategory.STANDARD) -> LineItem:
    return LineItem("Item", unit_price=Decimal(price), quantity=quantity, tax_category=category)


def _invoice(customer, *lines: LineItem, **kwargs) -> Invoice:
    invoice = Invoice(customer, issue_date=ISSUED, **kwargs)
    for line in lines:
        invoice.add(line)
    return invoice


def test_invoice_without_customer_has_no_discount_and_no_tax():
    invoice = _invoice(None, _line("20.00"))

    assert invoice.subtotal == Decimal("20.00")
    assert invoice.discount_total == Decimal("0.00")
    assert invoice.tax == Decimal("0.00")
    assert invoice.total == Decimal("20.00")


def test_standard_customer_pays_standard_rate_tax():
    # 20.00 + 19% = 23.80
    invoice = _invoice(_customer(), _line("20.00"))

    assert invoice.tax == Decimal("3.80")
    assert invoice.total == Decimal("23.80")


def test_each_tax_category_uses_its_own_rate():
    # 10.00 at 19% = 1.90, 24.00 at 7% = 1.68, 5.00 zero rated
    invoice = _invoice(
        _customer(),
        _line("10.00"),
        _line("12.00", 2, TaxCategory.REDUCED),
        _line("5.00", 1, TaxCategory.ZERO),
    )

    assert invoice.tax == Decimal("3.58")
    assert invoice.total == Decimal("42.58")


@pytest.mark.parametrize(
    "tier, discount",
    [(CustomerTier.STANDARD, "0.00"), (CustomerTier.SILVER, "5.00"), (CustomerTier.GOLD, "10.00")],
)
def test_customer_tier_takes_a_share_off_the_subtotal(tier, discount):
    invoice = _invoice(_customer(tier, tax_exempt=True), _line("100.00"))

    assert invoice.totals.tier_discount == Decimal(discount)
    assert invoice.total == Decimal("100.00") - Decimal(discount)


def test_tier_discount_lowers_the_tax_of_every_category_in_proportion():
    # subtotal 34.00, gold 10% = 3.40, standard base 9.00 -> 1.71, reduced base 21.60 -> 1.51
    invoice = _invoice(
        _customer(CustomerTier.GOLD),
        _line("2.50", 4),
        _line("12.00", 2, TaxCategory.REDUCED),
    )

    totals = invoice.totals
    assert totals.subtotal == Decimal("34.00")
    assert totals.tier_discount == Decimal("3.40")
    assert [(line.category, line.taxable_amount, line.tax) for line in totals.tax_lines] == [
        (TaxCategory.STANDARD, Decimal("9.00"), Decimal("1.71")),
        (TaxCategory.REDUCED, Decimal("21.60"), Decimal("1.51")),
    ]
    assert totals.tax == Decimal("3.22")
    assert totals.total == Decimal("33.82")


def test_taxable_amounts_add_up_to_the_discounted_subtotal():
    # subtotal 0.10, gold 10% = 0.01, net 0.09. Each half would round to 0.05,
    # so the last category takes the remainder.
    invoice = _invoice(
        _customer(CustomerTier.GOLD),
        _line("0.05"),
        _line("0.05", 1, TaxCategory.REDUCED),
    )

    totals = invoice.totals
    assert totals.net == Decimal("0.09")
    assert [line.taxable_amount for line in totals.tax_lines] == [Decimal("0.05"), Decimal("0.04")]


def test_fixed_coupon_is_taken_off_before_tax():
    # 20.00 - 5.00 = 15.00, + 19% = 17.85
    invoice = _invoice(_customer(), _line("20.00"))
    invoice.apply_coupon(Coupon("FIVEOFF", amount_off=Decimal("5.00")))

    assert invoice.totals.coupon_discount == Decimal("5.00")
    assert invoice.total == Decimal("17.85")


def test_percentage_coupon_applies_after_the_tier_discount():
    # 100.00 - silver 5.00 = 95.00, - 10% = 85.50, + 7.25% = 91.70
    invoice = _invoice(_customer(CustomerTier.SILVER, Address("US", "CA")), _line("100.00"))
    invoice.apply_coupon(Coupon("SAVE10", percent_off=Decimal("10")))

    totals = invoice.totals
    assert totals.tier_discount == Decimal("5.00")
    assert totals.coupon_discount == Decimal("9.50")
    assert totals.discount_total == Decimal("14.50")
    assert totals.net == Decimal("85.50")
    assert totals.tax == Decimal("6.20")
    assert totals.total == Decimal("91.70")


def test_coupon_minimum_spend_is_checked_after_the_tier_discount():
    # gold 10% brings 105.00 down to 94.50, below the 100.00 minimum
    invoice = _invoice(_customer(CustomerTier.GOLD, tax_exempt=True), _line("105.00"))
    invoice.apply_coupon(Coupon("BIG", amount_off=Decimal("20"), minimum_subtotal=Decimal("100")))

    assert invoice.totals.coupon_discount == Decimal("0.00")
    assert invoice.total == Decimal("94.50")


def test_fixed_coupon_cannot_make_the_total_negative():
    invoice = _invoice(_customer(), _line("3.00"))
    invoice.apply_coupon(Coupon("FIVEOFF", amount_off=Decimal("5.00")))

    assert invoice.totals.coupon_discount == Decimal("3.00")
    assert invoice.total == Decimal("0.00")


def test_tax_exempt_customer_pays_no_tax():
    invoice = _invoice(_customer(tax_exempt=True), _line("20.00"))

    assert invoice.tax == Decimal("0.00")
    assert invoice.totals.tax_lines == ()


def test_zero_rate_categories_have_no_tax_line():
    invoice = _invoice(_customer(), _line("20.00"), _line("5.00", 1, TaxCategory.ZERO))

    assert [line.category for line in invoice.totals.tax_lines] == [TaxCategory.STANDARD]


def test_tax_line_reports_the_rate_used():
    invoice = _invoice(_customer(address=Address("FR")), _line("10.00", 1, TaxCategory.REDUCED))

    (line,) = invoice.totals.tax_lines
    assert line.rate == Decimal("0.055")
    assert line.tax == Decimal("0.55")


def test_invoice_uses_a_custom_tax_table():
    table = TaxTable({"JP": TaxRates(standard=Decimal("0.10"), reduced=Decimal("0.08"))})
    invoice = _invoice(_customer(address=Address("JP")), _line("50.00"), tax_table=table)

    assert invoice.total == Decimal("55.00")


def test_invoice_rejects_customer_outside_the_tax_table():
    with pytest.raises(UnknownJurisdictionError):
        Invoice(_customer(address=Address("JP")))


def test_tax_exempt_customer_outside_the_tax_table_is_accepted():
    invoice = _invoice(_customer(address=Address("JP"), tax_exempt=True), _line("50.00"))

    assert invoice.total == Decimal("50.00")
