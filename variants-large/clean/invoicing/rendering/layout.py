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
    return summary_row(line.label(), line.tax)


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
        f"{day.isoformat():<{DAY_WIDTH}}{kind:<{KIND_WIDTH}}{truncate_middle(reference, REFERENCE_WIDTH - 1):<{REFERENCE_WIDTH}}"
        f"{format_amount(amount):>{AMOUNT_WIDTH}}{format_amount(balance):>{AMOUNT_WIDTH}}"
    )


def open_item_row(invoice_number: str, due: date, amount: Decimal) -> str:
    """Return one open invoice: number, due date and the amount still to pay."""
    return f"{truncate_middle(invoice_number, DESCRIPTION_WIDTH - 1):<{DESCRIPTION_WIDTH}}{'due ' + due.isoformat():<16}{format_amount(amount):>{AMOUNT_WIDTH}}"


def report_row(name: str, amounts: Iterable[Decimal]) -> str:
    """Return a report row: a name on the left and amounts in narrow columns."""
    cells = "".join(f"{format_amount(amount):>{REPORT_AMOUNT_WIDTH}}" for amount in amounts)
    return f"{shorten(name, REPORT_NAME_WIDTH - 1):<{REPORT_NAME_WIDTH}}{cells}"


def report_header(name_label: str, labels: Iterable[str]) -> str:
    """Return the header row that goes with report_row."""
    cells = "".join(f"{label:>{REPORT_AMOUNT_WIDTH}}" for label in labels)
    return f"{name_label:<{REPORT_NAME_WIDTH}}{cells}"


TEXT_WIDTH = 62
RULE_CHARACTER = "-"


def rule(width: int = TEXT_WIDTH) -> str:
    """Return a horizontal line of the given width."""
    return RULE_CHARACTER * width


def centered(text: str, width: int = TEXT_WIDTH) -> str:
    """Return the text centered in a line of the given width, without trailing spaces."""
    return text.center(width).rstrip()


def wrap(text: str, width: int = TEXT_WIDTH, indent: str = "") -> list[str]:
    """Break text into lines of at most width characters, at spaces.

    A word longer than the width gets a line of its own and is not cut. Runs of
    whitespace count as one space. Each line starts with the indent, which
    counts against the width. Empty text gives no lines.
    """
    room = max(width - len(indent), 1)
    lines: list[str] = []
    current = ""
    for word in text.split():
        candidate = f"{current} {word}" if current else word
        if len(candidate) <= room or not current:
            current = candidate
        else:
            lines.append(indent + current)
            current = word
    if current:
        lines.append(indent + current)
    return lines


def table(headers: list[str], rows: list[list[str]], right_aligned: set[int] | None = None) -> list[str]:
    """Return a table as lines: a header, a rule and the rows.

    Each column is as wide as its widest cell. Columns listed in
    right_aligned have their cells on the right, which suits amounts. Cells
    of a row that has too few cells stay empty.
    """
    right_aligned = right_aligned or set()
    widths = [max([len(header)] + [len(row[index]) for row in rows if index < len(row)]) for index, header in enumerate(headers)]

    def line(cells: list[str]) -> str:
        padded = [
            (cells[index] if index < len(cells) else "").rjust(width) if index in right_aligned else (cells[index] if index < len(cells) else "").ljust(width)
            for index, width in enumerate(widths)
        ]
        return "  ".join(padded).rstrip()

    return [line(headers), RULE_CHARACTER * len(line(headers)), *(line(row) for row in rows)]


def key_value_rows(pairs: list[tuple[str, str]]) -> list[str]:
    """Return label and value pairs as lines with the values lined up in one column."""
    width = max((len(label) for label, _ in pairs), default=0)
    return [f"{label + ':':<{width + 2}}{value}" for label, value in pairs]


def signed(amount: Decimal) -> str:
    """Format an amount with a plus sign for gains, a minus sign for losses, and none for zero."""
    text = format_amount(amount)
    return f"+{text}" if amount > 0 else text


def plural(count: int, singular: str, plural_form: str | None = None) -> str:
    """Return the count with its noun: "1 day", "2 days"."""
    noun = singular if count == 1 else (plural_form or singular + "s")
    return f"{count} {noun}"


BAR_FULL = "#"
BAR_EMPTY = "."


def bar(fraction: Decimal, width: int = 20) -> str:
    """Return a text bar for a fraction from 0 to 1: "#####..........". Values outside 0 to 1 are cut to it."""
    clamped = min(max(fraction, Decimal("0")), Decimal("1"))
    filled = int((clamped * width).to_integral_value(rounding="ROUND_HALF_UP"))
    return BAR_FULL * filled + BAR_EMPTY * (width - filled)


def bar_chart(items: list[tuple[str, Decimal]], width: int = 20) -> list[str]:
    """Return one line per item: a label, a bar scaled to the largest value, and the amount.

    Negative values and values of zero get an empty bar. When no value is
    above zero, every bar is empty.
    """
    if not items:
        return []
    label_width = max(len(label) for label, _ in items)
    largest = max((value for _, value in items), default=Decimal("0"))
    lines = []
    for label, value in items:
        fraction = value / largest if largest > 0 and value > 0 else Decimal("0")
        lines.append(f"{label:<{label_width}} {bar(fraction, width)} {format_amount(value):>12}")
    return lines


def indent(lines: Iterable[str], prefix: str = "  ") -> list[str]:
    """Return lines with a prefix in front of each. Empty lines stay empty."""
    return [f"{prefix}{line}" if line else line for line in lines]


def truncate_middle(text: str, width: int) -> str:
    """Cut text to width characters by dropping the middle and putting an ellipsis there. Short text stays as it is.

    It keeps both ends of long numbers and codes readable: "INV-2026-000123" at 11 becomes "INV-...0123".
    A width too small for an ellipsis cuts the end instead.
    """
    if len(text) <= width:
        return text
    if width <= len(ELLIPSIS) + 1:
        return text[:width]
    keep = width - len(ELLIPSIS)
    head = (keep + 1) // 2
    return text[:head] + ELLIPSIS + text[len(text) - (keep - head):]


def two_columns(left: list[str], right: list[str], gap: int = 4) -> list[str]:
    """Put two blocks of lines side by side. The left block is padded to its widest line.

    The shorter block gets empty lines at the end.
    """
    width = max((len(line) for line in left), default=0)
    rows = max(len(left), len(right))
    padded_left = left + [""] * (rows - len(left))
    padded_right = right + [""] * (rows - len(right))
    return [f"{a:<{width}}{' ' * gap}{b}".rstrip() for a, b in zip(padded_left, padded_right)]
