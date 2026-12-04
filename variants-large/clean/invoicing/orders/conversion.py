"""Conversion of shipped order lines into invoices."""

from datetime import date
from typing import TYPE_CHECKING

from invoicing.core.errors import OrderError
from invoicing.core.numbering import format_number
from invoicing.documents.line_item import LineItem
from invoicing.invoices.invoice import Invoice
from invoicing.orders.fulfillment import Fulfillment
from invoicing.tax.category import TaxCategory

if TYPE_CHECKING:
    from invoicing.orders.order import Order

NUMBER_WIDTH = 2
SHIPPING_SKU = "SHIPPING"


def invoice_shipped(order: "Order", fulfillment: Fulfillment, on: date) -> Invoice:
    """Build the invoice for goods that shipped and no invoice has billed.

    The invoice copies the order lines, with the quantities that shipped. When
    several order lines share a SKU, earlier lines are billed first. When the
    order has shipping rates, a shipping line follows the goods. The
    fulfillment is marked as invoiced after the invoice is built.

    Raises:
        OrderError: If nothing shipped is left to bill, or the goods are too
            heavy for one parcel.
        CouponError: If the order coupon is expired on the invoice date.
    """
    to_bill = fulfillment.uninvoiced
    if not to_bill:
        raise OrderError("no shipped goods are left to invoice")
    bills_whole_order = not fulfillment.invoice_count and fulfillment.is_complete and not fulfillment.cancelled
    invoice = Invoice(
        order.customer,
        issue_date=on,
        number=format_number(f"{order.number}-" if order.number else "INV-", fulfillment.invoice_count + 1, NUMBER_WIDTH),
        tax_table=order.tax_table,
        purchase_order=order.purchase_order,
    )
    lines = _billable_lines(order, fulfillment, to_bill)
    for line in lines:
        invoice.add(line)
    if bills_whole_order and order.coupon is not None:
        invoice.apply_coupon(order.coupon)
    shipping = _shipping_line(order, invoice, lines)
    if shipping is not None:
        invoice.add(shipping)
    fulfillment.mark_invoiced()
    order.remember_invoice(invoice)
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


def _shipping_line(order: "Order", invoice: Invoice, lines: list[LineItem]) -> LineItem | None:
    """Return the shipping line for the goods on the invoice, or None when shipping is free or not charged."""
    rates = order.shipping_rates
    if rates is None:
        return None
    weight = sum(line.total_weight_grams for line in lines)
    charge = rates.charge(weight, invoice.totals.net, order.customer.address.country)
    if not charge:
        return None
    return LineItem("Shipping", charge, 1, TaxCategory.STANDARD, SHIPPING_SKU)
