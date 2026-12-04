"""Plain-text rendering of an invoice, for email bodies and printouts."""

from invoicing.invoices.invoice import Invoice
from invoicing.rendering import layout


def render_invoice(invoice: Invoice) -> str:
    """Return the invoice as fixed-width text: header, one row per line item, then totals."""
    return layout.join_sections(
        [
            _header(invoice),
            [layout.item_row(item) for item in invoice.line_items],
            layout.summary_rows(invoice.totals, invoice.customer, invoice.coupon, invoice.tax_table),
        ]
    )


def _header(invoice: Invoice) -> list[str]:
    title = f"Invoice {invoice.number}" if invoice.number else "Invoice"
    lines = [title, f"Issued: {invoice.issue_date.isoformat()}", f"Due: {invoice.due_date.isoformat()}"]
    if invoice.customer is not None:
        lines.append(layout.bill_to(invoice.customer))
    return lines
