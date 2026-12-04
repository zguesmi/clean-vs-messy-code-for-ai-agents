"""Text layout shared by every document: column widths, shortening and totals rows."""

from collections.abc import Iterable
from datetime import date
from decimal import Decimal

from invoicing.core.money import format_amount
from invoicing.customers.customer import Customer
from invoicing.discounts.coupons import Coupon
from invoicing.discounts.tiers import tier_discount_rate
from invoicing.documents.line_item import LineItem
from invoicing.documents.totals import InvoiceTotals
from invoicing.tax.calculation import TaxLine
from invoicing.tax.table import TaxTable
from invoicing.tax.taxable import TaxTreatment, tax_treatment

DESCRIPTION_WIDTH = 20
QUANTITY_WIDTH = 12
LABEL_WIDTH = 32
AMOUNT_WIDTH = 12
ELLIPSIS = "..."


def join_sections(sections: Iterable[list[str]]) -> str:
    """Join sections of lines: one line break inside a section, a blank line between sections.

    Empty sections are dropped.
    """
    return "\n\n".join("\n".join(section) for section in sections if section)


def bill_to(customer: Customer) -> str:
    """Return the "Bill to" line of a document."""
    return f"Bill to: {customer.name} ({customer.customer_id}), {customer.address.code}"


def item_row(item: LineItem) -> str:
    """Return one line item as a row: description, quantity times unit price, line total."""
    description = shorten(item.description, DESCRIPTION_WIDTH - 1)
    quantity = f"{item.quantity} x {format_amount(item.unit_price)}"
    return f"{description:<{DESCRIPTION_WIDTH}}{quantity:>{QUANTITY_WIDTH}}{format_amount(item.total):>{AMOUNT_WIDTH}}"


def summary_row(label: str, amount: Decimal) -> str:
    """Return a label on the left and an amount on the right."""
    return f"{label:<{LABEL_WIDTH}}{format_amount(amount):>{AMOUNT_WIDTH}}"


def summary_rows(
    totals: InvoiceTotals, customer: Customer | None, coupon: Coupon | None, tax_table: TaxTable | None = None
) -> list[str]:
    """Return the totals block: subtotal, discounts, tax and total."""
    rows = [summary_row("Subtotal", totals.subtotal)]
    if totals.tier_discount:
        rate = percent(tier_discount_rate(customer))
        rows.append(summary_row(f"{customer.tier.value.capitalize()} tier discount ({rate})", -totals.tier_discount))
    if totals.coupon_discount:
        rows.append(summary_row(f"Coupon {coupon.code}", -totals.coupon_discount))
    if customer is not None and customer.tax_exempt:
        rows.append("Tax exempt")
    elif tax_table is not None and tax_treatment(customer, tax_table) is TaxTreatment.REVERSE_CHARGE:
        rows.append("Reverse charge")
    rows.extend(_tax_row(line) for line in totals.tax_lines)
    rows.append(summary_row("Total", totals.total))
    return rows


def _tax_row(line: TaxLine) -> str:
    label = f"Tax {line.category.value} {percent(line.rate)} on {format_amount(line.taxable_amount)}"
    return summary_row(label, line.tax)


def percent(rate: Decimal) -> str:
    """Format a rate as a percentage without trailing zeros: 0.19 is 19%, 0.0725 is 7.25%."""
    return f"{(rate * 100).normalize():f}%"


def shorten(text: str, width: int) -> str:
    """Cut text to width characters. A cut text ends in an ellipsis."""
    if len(text) <= width:
        return text
    return text[: width - len(ELLIPSIS)] + ELLIPSIS


DAY_WIDTH = 11
KIND_WIDTH = 13
REFERENCE_WIDTH = 14
REPORT_NAME_WIDTH = 16
REPORT_AMOUNT_WIDTH = 11


def entry_row(day: date, kind: str, reference: str, amount: Decimal, balance: Decimal) -> str:
    """Return one account entry: day, kind, reference, amount and running balance."""
    return (
        f"{day.isoformat():<{DAY_WIDTH}}{kind:<{KIND_WIDTH}}{shorten(reference, REFERENCE_WIDTH - 1):<{REFERENCE_WIDTH}}"
        f"{format_amount(amount):>{AMOUNT_WIDTH}}{format_amount(balance):>{AMOUNT_WIDTH}}"
    )


def open_item_row(invoice_number: str, due: date, amount: Decimal) -> str:
    """Return one open invoice: number, due date and the amount still to pay."""
    return f"{shorten(invoice_number, DESCRIPTION_WIDTH - 1):<{DESCRIPTION_WIDTH}}{'due ' + due.isoformat():<16}{format_amount(amount):>{AMOUNT_WIDTH}}"


def report_row(name: str, amounts: Iterable[Decimal]) -> str:
    """Return a report row: a name on the left and amounts in narrow columns."""
    cells = "".join(f"{format_amount(amount):>{REPORT_AMOUNT_WIDTH}}" for amount in amounts)
    return f"{shorten(name, REPORT_NAME_WIDTH - 1):<{REPORT_NAME_WIDTH}}{cells}"


def report_header(name_label: str, labels: Iterable[str]) -> str:
    """Return the header row that goes with report_row."""
    cells = "".join(f"{label:>{REPORT_AMOUNT_WIDTH}}" for label in labels)
    return f"{name_label:<{REPORT_NAME_WIDTH}}{cells}"
