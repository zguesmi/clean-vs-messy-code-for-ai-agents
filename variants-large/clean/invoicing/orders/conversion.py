"""Conversion of shipped order lines into invoices."""

from datetime import date
from typing import TYPE_CHECKING

from invoicing.core.errors import OrderError
from invoicing.core.numbering import format_number
from invoicing.documents.line_item import LineItem
from invoicing.invoices.invoice import Invoice
from invoicing.orders.fulfillment import Fulfillment

if TYPE_CHECKING:
    from invoicing.orders.order import Order

NUMBER_WIDTH = 2


def invoice_shipped(order: "Order", fulfillment: Fulfillment, on: date) -> Invoice:
    """Build the invoice for goods that shipped and no invoice has billed.

    The invoice copies the order lines, with the quantities that shipped. When
    several order lines share a SKU, earlier lines are billed first. The
    fulfillment is marked as invoiced after the invoice is built.

    Raises:
        OrderError: If nothing shipped is left to bill.
        CouponError: If the order coupon is expired on the invoice date.
    """
    to_bill = fulfillment.uninvoiced
    if not to_bill:
        raise OrderError("no shipped goods are left to invoice")
    bills_whole_order = not fulfillment.invoice_count and fulfillment.is_complete
    invoice = Invoice(
        order.customer,
        issue_date=on,
        number=format_number(f"{order.number}-" if order.number else "INV-", fulfillment.invoice_count + 1, NUMBER_WIDTH),
        tax_table=order.tax_table,
    )
    for line in _billable_lines(order, fulfillment, to_bill):
        invoice.add(line)
    if bills_whole_order and order.coupon is not None:
        invoice.apply_coupon(order.coupon)
    fulfillment.mark_invoiced()
    return invoice


def _billable_lines(order: "Order", fulfillment: Fulfillment, to_bill: dict[str, int]) -> list[LineItem]:
    """Cut the order lines down to the units to bill, skipping units billed before."""
    to_skip = {sku: fulfillment.invoiced_quantity(sku) for sku in to_bill}
    remaining = dict(to_bill)
    billable = []
    for line in order.line_items:
        if line.sku not in remaining:
            continue
        skipped = min(to_skip[line.sku], line.quantity)
        to_skip[line.sku] -= skipped
        quantity = min(line.quantity - skipped, remaining[line.sku])
        remaining[line.sku] -= quantity
        if quantity:
            billable.append(line.with_quantity(quantity))
    return billable
