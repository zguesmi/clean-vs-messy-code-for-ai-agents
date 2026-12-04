"""Plain-text rendering of a customer statement."""

from decimal import Decimal

from invoicing.core.money import format_amount
from invoicing.customers.customer import Customer
from invoicing.rendering import layout
from invoicing.reporting.statement import INVOICE, AccountSummary, Statement


def render_statement(statement: Statement) -> str:
    """Return the statement as fixed-width text.

    The text has a header, the opening balance, one row per entry, the closing
    balance and, when invoices are still open, one row per open invoice.
    """
    return layout.join_sections(
        [
            [f"Statement {statement.customer_id}", f"Period: {statement.start.isoformat()} to {statement.end.isoformat()}"],
            _account(statement),
            _open_items(statement),
        ]
    )


def _account(statement: Statement) -> list[str]:
    rows = [layout.summary_row("Opening balance", statement.opening_balance)]
    rows += [layout.entry_row(entry.day, entry.kind, entry.reference, entry.amount, entry.balance) for entry in statement.entries]
    rows.append(layout.summary_row("Closing balance", statement.closing_balance))
    return rows


def _open_items(statement: Statement) -> list[str]:
    if not statement.open_items:
        return []
    return ["Open invoices"] + [
        layout.open_item_row(item.invoice_number, item.due_date, item.open_amount) for item in statement.open_items
    ]


def render_statement_letter(statement: Statement, customer: Customer, summary: AccountSummary | None = None) -> str:
    """Return the statement as a letter to a customer.

    The letter has the postal address of the customer, the statement itself,
    and a closing line. When invoices are open it says how much is overdue,
    if the account summary of the end day is given.
    """
    address = [customer.name, *customer.address.format_lines()]
    greeting = [f"Dear {customer.name},", "please find the statement of your account below."]
    closing = []
    if summary is not None and summary.overdue_total > 0:
        closing.append(f"Of the open invoices, {format_amount(summary.overdue_total)} is past its due date. Please pay it soon.")
    closing.append("Thank you for your business.")
    return layout.join_sections([address, greeting, [render_statement(statement)], layout.wrap(" ".join(closing))])


def render_statement_summary(statement: Statement) -> str:
    """Return a statement in short: the period, the money in and out, and the balances.

    Money out is the invoices. Money in is the payments and credit notes.
    """
    invoiced = sum((entry.amount for entry in statement.entries if entry.kind == INVOICE), Decimal("0.00"))
    received = -sum((entry.amount for entry in statement.entries if entry.kind != INVOICE), Decimal("0.00"))
    pairs = [
        ("Opening balance", format_amount(statement.opening_balance)),
        ("Invoiced", format_amount(invoiced)),
        ("Paid and credited", format_amount(received)),
        ("Closing balance", format_amount(statement.closing_balance)),
        ("Open invoices", str(len(statement.open_items))),
    ]
    heading = [f"Statement {statement.customer_id} from {statement.start.isoformat()} to {statement.end.isoformat()}"]
    return layout.join_sections([heading, layout.key_value_rows(pairs)])
