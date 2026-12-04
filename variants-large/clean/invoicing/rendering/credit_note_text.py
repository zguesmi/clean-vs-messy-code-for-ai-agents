"""Plain-text rendering of a credit note."""

from collections.abc import Iterable
from decimal import Decimal

from invoicing.core.money import format_amount
from invoicing.credit_notes.credit_note import CreditNote
from invoicing.credit_notes.crediting import credit_summary
from invoicing.customers.credit_limit import CreditReview
from invoicing.invoices.invoice import Invoice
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


def render_credit_overview(invoice: Invoice) -> str:
    """Return the credit notes of an invoice as a table, with the total, the credited amount and what is left to credit.

    An invoice without credit notes says so.
    """
    summary = credit_summary(invoice)
    title = [f"Credits of invoice {invoice.number}" if invoice.number else "Credits of invoice"]
    if not invoice.credit_notes:
        notes = ["No credit notes"]
    else:
        rows = [
            [note.number, note.issue_date.isoformat(), note.reason_code.value, format_amount(note.total)]
            for note in invoice.credit_notes
        ]
        notes = layout.table(["Credit note", "Issued", "Reason", "Total"], rows, right_aligned={3})
    totals = layout.key_value_rows(
        [
            ("Invoice total", format_amount(invoice.total)),
            ("Credited", format_amount(summary.credited)),
            ("Left to credit", format_amount(summary.remaining)),
        ]
    )
    return layout.join_sections([title, notes, totals])


def render_credit_review(review: CreditReview) -> str:
    """Return a credit limit review as text: the customer, the old and new limit, the action and the reason."""
    pairs = [
        ("Customer", review.customer_id),
        ("Current limit", format_amount(review.current_limit)),
        ("Suggested limit", format_amount(review.suggested_limit)),
        ("Action", review.action),
        ("Reason", review.reason),
    ]
    return layout.join_sections([["Credit limit review"], layout.key_value_rows(pairs)])


def render_credit_note_list(notes: Iterable[CreditNote]) -> str:
    """Return credit notes as a table in the order given, with the total at the end."""
    notes = list(notes)
    if not notes:
        return "No credit notes"
    rows = [
        [note.number, note.issue_date.isoformat(), note.invoice_number, note.reason_code.value, format_amount(note.total)]
        for note in notes
    ]
    rows.append(["Total", "", "", "", format_amount(sum((note.total for note in notes), Decimal("0.00")))])
    return "\n".join(layout.table(["Credit note", "Issued", "Invoice", "Reason", "Total"], rows, right_aligned={4}))


def render_credit_note_with_invoice(credit_note: CreditNote, invoice: Invoice) -> str:
    """Return the credit note followed by where it leaves the invoice it credits.

    The lines show the total of the invoice, everything credited so far and
    what is left to credit.
    """
    summary = credit_summary(invoice)
    position = layout.key_value_rows(
        [
            (f"Invoice {invoice.number}" if invoice.number else "Invoice", format_amount(invoice.total)),
            ("Credited so far", format_amount(summary.credited)),
            ("Left to credit", format_amount(summary.remaining)),
        ]
    )
    return layout.join_sections([[render_credit_note(credit_note)], position])
