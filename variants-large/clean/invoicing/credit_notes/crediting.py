"""Crediting an invoice: which lines a credit note takes and how much it may credit."""

from collections.abc import Iterable
from dataclasses import dataclass
from datetime import date
from decimal import Decimal

from invoicing.catalog.bundles import Bundle
from invoicing.core.errors import CreditNoteError
from invoicing.core.money import ZERO, format_amount, sum_amounts, to_non_negative
from invoicing.core.numbering import format_number
from invoicing.credit_notes.credit_note import CreditNote, CreditReason
from invoicing.documents.line_item import LineItem
from invoicing.invoices.invoice import Invoice
from invoicing.orders.conversion import SHIPPING_SKU

NUMBER_WIDTH = 2


@dataclass(frozen=True)
class CreditSummary:
    """What an invoice has had credited so far.

    remaining is the total the invoice may still credit. fully_credited is
    true when nothing is left.
    """

    credited: Decimal
    remaining: Decimal
    notes: int

    @property
    def fully_credited(self) -> bool:
        return self.remaining <= 0


def credit_invoice(
    invoice: Invoice,
    lines: Iterable[LineItem] | None = None,
    *,
    issue_date: date | None = None,
    reason: str = "",
    reason_code: CreditReason = CreditReason.OTHER,
) -> CreditNote:
    """Credit an invoice, in whole or in part, and return the credit note.

    Args:
        invoice: The invoice to credit.
        lines: The lines to credit. A line matches an invoice line when
            description, unit price, tax category and SKU are equal. Its
            quantity is the number of units to credit. None credits every
            unit that no earlier credit note took.
        issue_date: The date of the credit note. Defaults to today.
        reason: Why the invoice is credited, in words.
        reason_code: Why the invoice is credited, as a code for reports.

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
        reason_code=reason_code,
    )
    _check_amount_limit(invoice, credit_note)
    invoice.record_credit_note(credit_note)
    return credit_note


def credit_price_difference(
    invoice: Invoice, sku: str, new_unit_price: Decimal, *, issue_date: date | None = None, reason: str = ""
) -> CreditNote:
    """Credit the difference when the invoice charged a SKU too much.

    The note credits, for every unit of the SKU that no earlier note took,
    the old unit price less the new one. It is a price adjustment.

    Raises:
        CreditNoteError: If the invoice has no line with the SKU, the new price
            is not below the invoiced price, or nothing of the SKU is left.
    """
    new_price = to_non_negative(new_unit_price, "new_unit_price")
    wanted = sku.strip().upper()
    remaining = _remaining_quantities(invoice)
    lines = []
    for key, quantity in remaining.items():
        if key.sku != wanted:
            continue
        if new_price >= key.unit_price:
            raise CreditNoteError(f"new price {format_amount(new_price)} is not below the invoiced price {format_amount(key.unit_price)}")
        if quantity > 0:
            lines.append(LineItem(f"{key.description} (price adjustment)", key.unit_price - new_price, quantity, key.tax_category, key.sku))
    if not lines:
        raise CreditNoteError(f"invoice {invoice.number} has no uncredited units of {wanted}")
    return _credit_adjustment(invoice, lines, issue_date, reason or "Price adjustment", CreditReason.PRICE_ADJUSTMENT)


def credit_bundle_component(
    invoice: Invoice, bundle: Bundle, component_sku: str, quantity: int = 1, *, issue_date: date | None = None
) -> CreditNote:
    """Credit one component of a bundle that was invoiced, for a number of bundles.

    The credit is the share of the bundle price that belongs to the
    component, as Bundle.component_allocation works it out.

    Raises:
        CreditNoteError: If the SKU is not a component of the bundle, the
            invoice has fewer bundles than quantity, or quantity is below one.
    """
    wanted = component_sku.strip().upper()
    shares = bundle.component_allocation()
    if wanted not in shares:
        raise CreditNoteError(f"{wanted} is not a component of bundle {bundle.sku}")
    if quantity < 1:
        raise CreditNoteError("quantity must be at least 1")
    bundle_line = next((key for key, left in _remaining_quantities(invoice).items() if key.sku == bundle.sku and left >= quantity), None)
    if bundle_line is None:
        raise CreditNoteError(f"invoice {invoice.number} has fewer than {quantity} uncredited units of bundle {bundle.sku}")
    component = next(product for product, _ in bundle.components if product.sku == wanted)
    line = LineItem(f"{component.name} of {bundle_line.description}", shares[wanted], quantity, bundle_line.tax_category, bundle.sku)
    return _credit_adjustment(invoice, [line], issue_date, f"Component {wanted} of bundle {bundle.sku}", CreditReason.RETURN)


def credit_shipping(invoice: Invoice, *, issue_date: date | None = None, reason: str = "") -> CreditNote:
    """Credit the shipping line of an invoice, for example after a late delivery.

    Raises:
        CreditNoteError: If the invoice has no shipping line or it is credited already.
    """
    lines = [
        key.with_quantity(quantity)
        for key, quantity in _remaining_quantities(invoice).items()
        if key.sku == SHIPPING_SKU and quantity > 0
    ]
    if not lines:
        raise CreditNoteError(f"invoice {invoice.number} has no shipping to credit")
    return credit_invoice(invoice, lines, issue_date=issue_date, reason=reason or "Shipping credited", reason_code=CreditReason.GOODWILL)


def credit_summary(invoice: Invoice) -> CreditSummary:
    """Return how much of an invoice is credited and how much it may still credit."""
    credited = sum_amounts(note.total for note in invoice.credit_notes)
    return CreditSummary(credited, max(invoice.total - credited, ZERO), len(invoice.credit_notes))


def uncredited_lines(invoice: Invoice) -> tuple[LineItem, ...]:
    """Return the invoice lines with the units no credit note has taken, in invoice order.

    Lines that are fully credited are left out.
    """
    return tuple(key.with_quantity(quantity) for key, quantity in _remaining_quantities(invoice).items() if quantity > 0)


def _credit_adjustment(invoice: Invoice, lines: list[LineItem], issue_date: date | None, reason: str, code: CreditReason) -> CreditNote:
    """Make a credit note for lines that are not copies of invoice lines, and check its amount."""
    credit_note = CreditNote(
        invoice.customer,
        format_number(f"CN-{invoice.number}-" if invoice.number else "CN-", len(invoice.credit_notes) + 1, NUMBER_WIDTH),
        lines,
        invoice_number=invoice.number,
        issue_date=issue_date,
        reason=reason,
        tax_table=invoice.tax_table,
        reason_code=code,
    )
    _check_amount_limit(invoice, credit_note)
    invoice.record_credit_note(credit_note)
    return credit_note


def _line_key(line: LineItem) -> LineItem:
    """Return the line with quantity one. Two lines with the same key are the same goods."""
    return line.with_quantity(1)


def _remaining_quantities(invoice: Invoice) -> dict[LineItem, int]:
    """Units of each invoice line that no credit note has taken yet.

    Adjustment notes, such as price adjustments, do not take units.
    """
    remaining: dict[LineItem, int] = {}
    for line in invoice.line_items:
        key = _line_key(line)
        remaining[key] = remaining.get(key, 0) + line.quantity
    for credit_note in invoice.credit_notes:
        if credit_note.reason_code is CreditReason.PRICE_ADJUSTMENT:
            continue
        for line in credit_note.line_items:
            key = _line_key(line)
            if key in remaining:
                remaining[key] -= line.quantity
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
