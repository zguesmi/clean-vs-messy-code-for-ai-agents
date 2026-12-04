"""Plain-text rendering of a credit note."""

from invoicing.credit_notes.credit_note import CreditNote
from invoicing.rendering import layout


def render_credit_note(credit_note: CreditNote) -> str:
    """Return the credit note as fixed-width text: header, one row per line item, then totals."""
    return layout.join_sections(
        [
            _header(credit_note),
            [layout.item_row(item) for item in credit_note.line_items],
            layout.summary_rows(credit_note.totals, credit_note.customer, credit_note.coupon, credit_note.tax_table),
        ]
    )


def _header(credit_note: CreditNote) -> list[str]:
    title = f"Credit note {credit_note.number}" if credit_note.number else "Credit note"
    lines = [title, f"Issued: {credit_note.issue_date.isoformat()}"]
    if credit_note.invoice_number:
        lines.append(f"Credits invoice: {credit_note.invoice_number}")
    if credit_note.reason:
        lines.append(f"Reason: {credit_note.reason}")
    if credit_note.customer is not None:
        lines.append(layout.bill_to(credit_note.customer))
    return lines
