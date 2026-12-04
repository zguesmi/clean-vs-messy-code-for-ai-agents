"""Plain-text rendering of the documents that bill: invoices and orders."""

from collections.abc import Iterable
from datetime import date
from html import escape

from invoicing.core.money import format_amount, format_percent
from invoicing.invoices.invoice import Invoice
from invoicing.orders.fulfillment import Parcel
from invoicing.orders.order import Order, Quote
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


def render_invoice_markdown(invoice: Invoice) -> str:
    """Return the invoice as Markdown: a heading, a table of lines and a list of totals.

    Characters that Markdown reads as markup are escaped in names and descriptions.
    """
    title = f"# Invoice {_escape_markdown(invoice.number)}" if invoice.number else "# Invoice"
    meta = [f"Issued: {invoice.issue_date.isoformat()}  ", f"Due: {invoice.due_date.isoformat()}  "]
    if invoice.customer is not None:
        meta.append(f"Bill to: {_escape_markdown(invoice.customer.name)} ({_escape_markdown(invoice.customer.customer_id)})")
    rows = ["| Description | Quantity | Unit price | Total |", "|---|---:|---:|---:|"]
    rows += [
        f"| {_escape_markdown(item.description)} | {item.quantity} | {format_amount(item.unit_price)} | {format_amount(item.total)} |"
        for item in invoice.line_items
    ]
    totals = invoice.totals
    lines = [f"- Subtotal: {format_amount(totals.subtotal)}"]
    if totals.discount_total:
        lines.append(f"- Discounts: -{format_amount(totals.discount_total)}")
    lines.extend(f"- Tax {line.category.value} {format_percent(line.rate)}: {format_amount(line.tax)}" for line in totals.tax_lines)
    lines.append(f"- **Total: {format_amount(totals.total)}**")
    return "\n\n".join(["\n".join([title]), "\n".join(meta), "\n".join(rows), "\n".join(lines)])


def render_invoice_html(invoice: Invoice) -> str:
    """Return the invoice as a small HTML document with a table of lines and the totals.

    All text is escaped, so a description with markup shows as text.
    """
    heading = escape(f"Invoice {invoice.number}" if invoice.number else "Invoice")
    rows = "".join(
        f"<tr><td>{escape(item.description)}</td><td class=\"num\">{item.quantity}</td>"
        f"<td class=\"num\">{format_amount(item.unit_price)}</td><td class=\"num\">{format_amount(item.total)}</td></tr>"
        for item in invoice.line_items
    )
    totals = invoice.totals
    footer = f"<tr><th colspan=\"3\">Total</th><td class=\"num\">{format_amount(totals.total)}</td></tr>"
    bill_to = f"<p>Bill to: {escape(invoice.customer.name)} ({escape(invoice.customer.customer_id)})</p>" if invoice.customer else ""
    return (
        f"<!DOCTYPE html>\n<html><head><meta charset=\"utf-8\"><title>{heading}</title></head><body>\n"
        f"<h1>{heading}</h1>\n<p>Issued {invoice.issue_date.isoformat()}, due {invoice.due_date.isoformat()}</p>\n{bill_to}\n"
        f"<table><thead><tr><th>Description</th><th>Quantity</th><th>Unit price</th><th>Total</th></tr></thead>\n"
        f"<tbody>{rows}</tbody><tfoot>{footer}</tfoot></table>\n</body></html>"
    )


_MARKDOWN_SPECIAL = "\\`*_{}[]<>()#+-.!|"


def _escape_markdown(text: str) -> str:
    return "".join(f"\\{character}" if character in _MARKDOWN_SPECIAL else character for character in text)


def render_quote(quote: Quote) -> str:
    """Return the quote as text: header with its status and last valid day, one row per line, then totals."""
    title = f"Quote {quote.number}" if quote.number else "Quote"
    header = [title, f"Date: {quote.quote_date.isoformat()}", f"Status: {quote.status.value}"]
    if quote.valid_until is not None:
        header.append(f"Valid until: {quote.valid_until.isoformat()}")
    header.append(layout.bill_to(quote.customer))
    return layout.join_sections(
        [
            header,
            [layout.item_row(item) for item in quote.line_items],
            layout.summary_rows(quote.totals, quote.customer, quote.coupon, quote.tax_table),
        ]
    )


def render_parcels(parcels: Iterable[Parcel]) -> str:
    """Return parcels as a table of their contents and weight, with the number of parcels at the end."""
    parcels = list(parcels)
    rows = [
        [str(number), ", ".join(f"{quantity} x {sku}" for sku, quantity in parcel.items), f"{parcel.weight_grams} g"]
        for number, parcel in enumerate(parcels, start=1)
    ]
    table = layout.table(["Parcel", "Contents", "Weight"], rows, right_aligned={2}) if rows else ["Nothing to pack"]
    return layout.join_sections([["Parcels"], table, [layout.plural(len(parcels), "parcel")]])


def render_order_history(order: Order, today: date) -> str:
    """Return the life of an order as a table: each status, the day it started and how many days the order stayed in it.

    The current status is counted up to today.
    """
    rows = [
        [change.status.value, change.changed_on.isoformat(), str(order.days_in_status(change.status, today))]
        for change in order.history
    ]
    title = f"History of order {order.number}" if order.number else "History of order"
    return layout.join_sections([[title], layout.table(["Status", "Since", "Days"], rows, right_aligned={2})])
