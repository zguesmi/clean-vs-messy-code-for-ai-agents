"""Plain-text rendering of a customer statement."""

from invoicing.rendering import layout
from invoicing.reporting.statement import Statement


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
