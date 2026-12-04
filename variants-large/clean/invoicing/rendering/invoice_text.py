"""Plain-text rendering of the documents that bill: invoices and orders."""

from invoicing.core.money import format_amount
from invoicing.invoices.invoice import Invoice
from invoicing.orders.order import Order
from invoicing.rendering import layout


def render_invoice(invoice: Invoice) -> str:
    """Return the invoice as fixed-width text: header, one row per line item, then totals.

    An invoice with a purchase order, payment terms, an early payment
    discount or notes shows them after the totals.
    """
    return layout.join_sections(
        [
            _header(invoice),
            [layout.item_row(item) for item in invoice.line_items],
            layout.summary_rows(invoice.totals, invoice.customer, invoice.coupon, invoice.tax_table),
            _conditions(invoice),
            layout.wrap(invoice.notes),
        ]
    )


def render_order(order: Order) -> str:
    """Return the order as text: header, one row per line, totals, then what has shipped and what waits.

    Shipments and backorder show once the order is confirmed.
    """
    return layout.join_sections(
        [
            _order_header(order),
            [layout.item_row(item) for item in order.line_items],
            layout.summary_rows(order.totals, order.customer, order.coupon, order.tax_table),
            _shipments(order),
            _backorder(order),
            layout.wrap(order.notes),
        ]
    )


def render_installments(invoice: Invoice, count: int) -> str:
    """Return the payment plan of an invoice as a table of due dates and amounts, with a total row."""
    plan = invoice.installments(count)
    rows = [[str(item.number), item.due_date.isoformat(), format_amount(item.amount)] for item in plan]
    rows.append(["", "Total", format_amount(sum(item.amount for item in plan))])
    title = [f"Payment plan for invoice {invoice.number}" if invoice.number else "Payment plan"]
    return layout.join_sections([title, layout.table(["No.", "Due", "Amount"], rows, right_aligned={2})])


def render_picking_list(picks: dict[str, int]) -> str:
    """Return a picking list as a table of SKUs and units, sorted by SKU, with the number of units in total."""
    rows = [[sku, str(quantity)] for sku, quantity in sorted(picks.items())]
    total = sum(picks.values())
    return layout.join_sections(
        [["Picking list"], layout.table(["SKU", "Units"], rows, right_aligned={1}) if rows else ["Nothing to pick"], [f"Total: {layout.plural(total, 'unit')}"]]
    )


def _header(invoice: Invoice) -> list[str]:
    title = f"Invoice {invoice.number}" if invoice.number else "Invoice"
    lines = [title, f"Issued: {invoice.issue_date.isoformat()}", f"Due: {invoice.due_date.isoformat()}"]
    if invoice.customer is not None:
        lines.append(layout.bill_to(invoice.customer))
    return lines


def _conditions(invoice: Invoice) -> list[str]:
    lines = []
    if invoice.purchase_order:
        lines.append(f"Your order: {invoice.purchase_order}")
    terms = invoice.terms
    if terms is not None:
        lines.append(f"Payment terms: {layout.plural(invoice.payment_terms_days, 'day')} net")
        if terms.has_early_discount:
            deadline = terms.discount_deadline(invoice.issue_date)
            lines.append(
                f"{terms.discount_percent.normalize():f}% discount if paid by {deadline.isoformat()}: "
                f"{format_amount(invoice.total - invoice.early_payment_discount_on(invoice.issue_date))}"
            )
    return lines


def _order_header(order: Order) -> list[str]:
    title = f"Order {order.number}" if order.number else "Order"
    lines = [title, f"Date: {order.order_date.isoformat()}", f"Status: {order.status.value}"]
    if order.purchase_order:
        lines.append(f"Your order: {order.purchase_order}")
    lines.append(layout.bill_to(order.customer))
    return lines


def _shipments(order: Order) -> list[str]:
    if not order.shipments:
        return []
    rows = [
        [shipment.shipped_on.isoformat(), shipment.sku, str(shipment.quantity), shipment.tracking]
        for shipment in order.shipments
    ]
    return ["Shipments", *layout.table(["Shipped", "SKU", "Units", "Tracking"], rows, right_aligned={2})]


def _backorder(order: Order) -> list[str]:
    if not order.backorder:
        return []
    return ["On backorder", *(f"{sku}: {layout.plural(quantity, 'unit')}" for sku, quantity in order.backorder.items())]
