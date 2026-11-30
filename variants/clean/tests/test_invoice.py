from decimal import Decimal

import pytest

from invoicing import Invoice, LineItem


def test_line_item_total_is_unit_price_times_quantity():
    item = LineItem("Notebook", unit_price=Decimal("2.50"), quantity=4)

    assert item.total == Decimal("10.00")


def test_line_item_rejects_zero_quantity():
    with pytest.raises(ValueError):
        LineItem("Notebook", unit_price=Decimal("2.50"), quantity=0)


def test_line_item_rejects_negative_unit_price():
    with pytest.raises(ValueError):
        LineItem("Notebook", unit_price=Decimal("-1.00"), quantity=1)


def test_empty_invoice_totals_zero():
    assert Invoice().total == Decimal("0.00")


def test_invoice_total_sums_line_items():
    invoice = Invoice()
    invoice.add(LineItem("Notebook", unit_price=Decimal("2.50"), quantity=4))
    invoice.add(LineItem("Pen", unit_price=Decimal("1.20"), quantity=3))

    assert invoice.total == Decimal("13.60")


def test_invoice_total_is_rounded_to_cents():
    invoice = Invoice()
    invoice.add(LineItem("Screw", unit_price=Decimal("0.125"), quantity=3))

    assert invoice.total == Decimal("0.38")


def test_invoice_lists_line_items_in_order_added():
    notebook = LineItem("Notebook", unit_price=Decimal("2.50"), quantity=1)
    pen = LineItem("Pen", unit_price=Decimal("1.20"), quantity=1)
    invoice = Invoice()
    invoice.add(notebook)
    invoice.add(pen)

    assert invoice.line_items == (notebook, pen)
