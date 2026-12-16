from datetime import date
from decimal import Decimal

from invoicing import (
    Address,
    Coupon,
    Customer,
    CustomerTier,
    Invoice,
    LineItem,
    TaxCategory,
    render_invoice,
)


def _gold_invoice() -> Invoice:
    customer = Customer("C-1", "Acme Ltd", Address("DE"), tier=CustomerTier.GOLD)
    invoice = Invoice(customer, issue_date=date(2026, 3, 2), number="INV-7")
    invoice.add(LineItem("Notebook", unit_price=Decimal("2.50"), quantity=4))
    invoice.add(
        LineItem("Field guide", unit_price=Decimal("12.00"), quantity=2, tax_category=TaxCategory.REDUCED)
    )
    invoice.apply_coupon(Coupon("FIVEOFF", amount_off=Decimal("5.00")))
    return invoice


def test_render_full_invoice():
    # subtotal 34.00, gold 10% = 3.40, coupon 5.00, net 25.60
    # standard base 7.53 -> 1.43, reduced base 18.07 -> 1.26, total 28.29
    expected = "\n".join(
        [
            "Invoice INV-7",
            "Issued: 2026-03-02",
            "Due: 2026-05-01",
            "Bill to: Acme Ltd (C-1), DE",
            "",
            "Notebook                4 x 2.50       10.00",
            "Field guide            2 x 12.00       24.00",
            "",
            "Subtotal                               34.00",
            "Gold tier discount (10%)               -3.40",
            "Coupon FIVEOFF                         -5.00",
            "Tax standard 19% on 7.53                1.43",
            "Tax reduced 7% on 18.07                 1.26",
            "Total                                  28.29",
        ]
    )

    assert render_invoice(_gold_invoice()) == expected


def test_render_invoice_without_customer_or_number_skips_those_lines():
    invoice = Invoice(issue_date=date(2026, 3, 2))
    invoice.add(LineItem("Pen", unit_price=Decimal("1.20"), quantity=3))

    lines = render_invoice(invoice).splitlines()

    assert lines[0] == "Invoice"
    assert not any(line.startswith("Bill to") for line in lines)
    assert not any(line.startswith(("Tax", "Coupon")) or "discount" in line for line in lines)
    assert lines[-1] == "Total                                   3.60"


def test_render_shows_region_and_rates_with_decimals():
    customer = Customer("C-2", "Sunset Inc", Address("US", "CA"))
    invoice = Invoice(customer, issue_date=date(2026, 3, 2))
    invoice.add(LineItem("Desk", unit_price=Decimal("1500.00"), quantity=1))

    text = render_invoice(invoice)

    assert "Bill to: Sunset Inc (C-2), US-CA" in text
    assert "Tax standard 7.25% on 1,500.00        108.75" in text
    assert text.endswith("Total                               1,608.75")


def test_render_marks_tax_exempt_customer():
    customer = Customer("C-3", "City School", Address("DE"), tax_exempt=True)
    invoice = Invoice(customer, issue_date=date(2026, 3, 2))
    invoice.add(LineItem("Pen", unit_price=Decimal("1.20"), quantity=1))

    assert "Tax exempt" in render_invoice(invoice).splitlines()


def test_render_shortens_long_descriptions():
    invoice = Invoice(issue_date=date(2026, 3, 2))
    invoice.add(LineItem("Extra large ergonomic office chair", unit_price=Decimal("1.00"), quantity=1))

    item_line = render_invoice(invoice).splitlines()[4]

    assert item_line.startswith("Extra large ergo...")
    assert len(item_line) == 44
