from decimal import Decimal

from invoicing import Invoice, LineItem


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
