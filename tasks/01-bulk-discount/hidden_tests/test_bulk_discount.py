from decimal import Decimal

from invoicing import Address, Coupon, Customer, Invoice, LineItem


def test_line_with_ten_units_gets_ten_percent_off():
    invoice = Invoice()
    invoice.add(LineItem("Notebook", unit_price=Decimal("2.50"), quantity=10))

    assert invoice.total == Decimal("22.50")


def test_line_with_nine_units_is_not_discounted():
    invoice = Invoice()
    invoice.add(LineItem("Notebook", unit_price=Decimal("3.00"), quantity=9))

    assert invoice.total == Decimal("27.00")


def test_discount_applies_only_to_bulk_lines():
    invoice = Invoice()
    invoice.add(LineItem("Pen", unit_price=Decimal("1.00"), quantity=20))
    invoice.add(LineItem("Stapler", unit_price=Decimal("8.00"), quantity=2))

    assert invoice.total == Decimal("34.00")


def test_bulk_line_discount_comes_before_coupon_and_tax():
    # line 10 x 10.00 = 100.00, -10% = 90.00, coupon -10.00 = 80.00, +19% = 95.20
    invoice = Invoice(Customer("C-1", "Acme Ltd", Address("DE")))
    invoice.add(LineItem("Chair", unit_price=Decimal("10.00"), quantity=10))
    invoice.apply_coupon(Coupon("TENOFF", amount_off=Decimal("10.00")))

    assert invoice.subtotal == Decimal("90.00")
    assert invoice.total == Decimal("95.20")
