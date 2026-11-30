"""Plain-text rendering of an invoice, for email bodies and printouts."""

from decimal import Decimal

from invoicing.customer import Customer
from invoicing.discounts import tier_discount_rate
from invoicing.invoice import Invoice
from invoicing.line_item import LineItem
from invoicing.money import format_amount
from invoicing.totals import InvoiceTotals, TaxLine

DESCRIPTION_WIDTH = 20
QUANTITY_WIDTH = 12
LABEL_WIDTH = 32
AMOUNT_WIDTH = 12
ELLIPSIS = "..."


def render_invoice(invoice: Invoice) -> str:
    """Return the invoice as fixed-width text: header, one row per line item, then totals."""
    totals = invoice.totals
    sections = [
        _header(invoice),
        [_item_row(item) for item in invoice.line_items],
        _summary(invoice, totals),
    ]
    return "\n\n".join("\n".join(section) for section in sections if section)


def _header(invoice: Invoice) -> list[str]:
    title = f"Invoice {invoice.number}" if invoice.number else "Invoice"
    lines = [title, f"Issued: {invoice.issue_date.isoformat()}", f"Due: {invoice.due_date.isoformat()}"]
    if invoice.customer is not None:
        lines.append(_bill_to(invoice.customer))
    return lines


def _bill_to(customer: Customer) -> str:
    address = customer.address
    location = f"{address.country}-{address.region}" if address.region else address.country
    return f"Bill to: {customer.name} ({customer.customer_id}), {location}"


def _item_row(item: LineItem) -> str:
    description = _shorten(item.description, DESCRIPTION_WIDTH - 1)
    quantity = f"{item.quantity} x {format_amount(item.unit_price)}"
    return f"{description:<{DESCRIPTION_WIDTH}}{quantity:>{QUANTITY_WIDTH}}{format_amount(item.total):>{AMOUNT_WIDTH}}"


def _summary(invoice: Invoice, totals: InvoiceTotals) -> list[str]:
    rows = [_summary_row("Subtotal", totals.subtotal)]
    if totals.tier_discount:
        tier = invoice.customer.tier
        rate = _percent(tier_discount_rate(invoice.customer))
        rows.append(_summary_row(f"{tier.value.capitalize()} tier discount ({rate})", -totals.tier_discount))
    if totals.coupon_discount:
        rows.append(_summary_row(f"Coupon {invoice.coupon.code}", -totals.coupon_discount))
    if invoice.customer is not None and invoice.customer.tax_exempt:
        rows.append("Tax exempt")
    rows.extend(_tax_row(line) for line in totals.tax_lines)
    rows.append(_summary_row("Total", totals.total))
    return rows


def _tax_row(line: TaxLine) -> str:
    label = f"Tax {line.category.value} {_percent(line.rate)} on {format_amount(line.taxable_amount)}"
    return _summary_row(label, line.tax)


def _summary_row(label: str, amount: Decimal) -> str:
    return f"{label:<{LABEL_WIDTH}}{format_amount(amount):>{AMOUNT_WIDTH}}"


def _percent(rate: Decimal) -> str:
    """Format a rate as a percentage without trailing zeros: 0.19 is 19%, 0.0725 is 7.25%."""
    return f"{(rate * 100).normalize():f}%"


def _shorten(text: str, width: int) -> str:
    if len(text) <= width:
        return text
    return text[: width - len(ELLIPSIS)] + ELLIPSIS
