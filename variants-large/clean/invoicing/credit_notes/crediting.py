"""Crediting an invoice: which lines a credit note takes and how much it may credit."""

from collections.abc import Iterable
from datetime import date

from invoicing.core.errors import CreditNoteError
from invoicing.core.money import format_amount, sum_amounts
from invoicing.core.numbering import format_number
from invoicing.credit_notes.credit_note import CreditNote
from invoicing.documents.line_item import LineItem
from invoicing.invoices.invoice import Invoice

NUMBER_WIDTH = 2


def credit_invoice(
    invoice: Invoice,
    lines: Iterable[LineItem] | None = None,
    *,
    issue_date: date | None = None,
    reason: str = "",
) -> CreditNote:
    """Credit an invoice, in whole or in part, and return the credit note.

    Args:
        invoice: The invoice to credit.
        lines: The lines to credit. A line matches an invoice line when
            description, unit price, tax category and SKU are equal. Its
            quantity is the number of units to credit. None credits every
            unit that no earlier credit note took.
        issue_date: The date of the credit note. Defaults to today.
        reason: Why the invoice is credited.

    Returns:
        The credit note. The invoice remembers it, so the next credit note
        cannot credit the same units again.

    Raises:
        CreditNoteError: If a line is not on the invoice, a line credits more
            units than are left, the invoice has nothing left to credit, or
            the credit notes of the invoice would add up to more than its total.
    """
    credited_before = invoice.credit_notes
    remaining = _remaining_quantities(invoice)
    if lines is None:
        chosen = [key.with_quantity(quantity) for key, quantity in remaining.items() if quantity > 0]
    else:
        chosen = _take_requested(remaining, lines)
    if not chosen:
        raise CreditNoteError(f"invoice {invoice.number} has nothing left to credit")
    credits_whole_invoice = lines is None and not credited_before
    credit_note = CreditNote(
        invoice.customer,
        format_number(f"CN-{invoice.number}-" if invoice.number else "CN-", len(credited_before) + 1, NUMBER_WIDTH),
        chosen,
        invoice_number=invoice.number,
        issue_date=issue_date,
        reason=reason,
        coupon=invoice.coupon if credits_whole_invoice else None,
        tax_table=invoice.tax_table,
    )
    _check_amount_limit(invoice, credit_note)
    invoice.record_credit_note(credit_note)
    return credit_note


def _line_key(line: LineItem) -> LineItem:
    """Return the line with quantity one. Two lines with the same key are the same goods."""
    return line.with_quantity(1)


def _remaining_quantities(invoice: Invoice) -> dict[LineItem, int]:
    """Units of each invoice line that no credit note has taken yet."""
    remaining: dict[LineItem, int] = {}
    for line in invoice.line_items:
        key = _line_key(line)
        remaining[key] = remaining.get(key, 0) + line.quantity
    for credit_note in invoice.credit_notes:
        for line in credit_note.line_items:
            remaining[_line_key(line)] -= line.quantity
    return remaining


def _take_requested(remaining: dict[LineItem, int], lines: Iterable[LineItem]) -> list[LineItem]:
    """Take the requested units from remaining and return the lines to credit."""
    chosen = []
    for line in lines:
        key = _line_key(line)
        if key not in remaining:
            raise CreditNoteError(f"invoice has no line {line.description!r}")
        if line.quantity > remaining[key]:
            raise CreditNoteError(
                f"cannot credit {line.quantity} of {line.description!r}, only {remaining[key]} left"
            )
        remaining[key] -= line.quantity
        chosen.append(line)
    return chosen


def _check_amount_limit(invoice: Invoice, credit_note: CreditNote) -> None:
    credited = sum_amounts(note.total for note in invoice.credit_notes) + credit_note.total
    if credited > invoice.total:
        raise CreditNoteError(
            f"credit notes of invoice {invoice.number} would add up to {format_amount(credited)}, "
            f"more than its total {format_amount(invoice.total)}"
        )
