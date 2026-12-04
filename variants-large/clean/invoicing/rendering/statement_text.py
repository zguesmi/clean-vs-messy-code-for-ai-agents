"""Plain-text rendering of a customer statement."""

from collections.abc import Iterable
from decimal import Decimal

from invoicing.core.money import format_amount
from invoicing.customers.credit_limit import credit_limit_for
from invoicing.customers.customer import Customer
from invoicing.discounts.tiers import tier_benefits
from invoicing.payments.allocation import Allocation
from invoicing.payments.ledger import LedgerEvent
from invoicing.payments.payment import Payment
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
    address = layout.two_columns([customer.name, *customer.address.format_lines()], [f"Statement date: {statement.end.isoformat()}"])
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


def render_payment_receipt(payment: Payment, allocations: Iterable[Allocation]) -> str:
    """Return a receipt for a payment: who paid, how, how much, and the invoices it settled.

    What the allocations do not cover stays with the customer as credit.
    """
    allocations = list(allocations)
    header = [
        f"Receipt for payment of {format_amount(payment.amount)}",
        f"Received: {payment.received_on.isoformat()}",
        f"Customer: {payment.customer_id}",
        f"Method: {payment.method.value}",
    ]
    if payment.reference:
        header.append(f"Reference: {payment.reference}")
    applied = sum((allocation.amount for allocation in allocations), Decimal("0.00"))
    rows = [[allocation.invoice_number, format_amount(allocation.amount)] for allocation in allocations]
    body = layout.table(["Invoice", "Paid"], rows, right_aligned={1}) if rows else ["No invoice was open"]
    footer = [f"On account: {format_amount(payment.amount - applied)}"] if payment.amount > applied else []
    return layout.join_sections([header, body, footer])


def render_account_history(events: Iterable[LedgerEvent], customer_id: str) -> str:
    """Return the audit trail of a customer as a table in the order given, with a heading."""
    rows = [[event.day.isoformat(), event.kind, event.reference, format_amount(event.amount)] for event in events]
    if not rows:
        return layout.join_sections([[f"Account history of {customer_id}"], ["Nothing recorded"]])
    return layout.join_sections(
        [[f"Account history of {customer_id}"], layout.table(["Day", "Kind", "Reference", "Amount"], rows, right_aligned={3})]
    )


def render_full_statement(statement: Statement, summary: AccountSummary) -> str:
    """Return the statement followed by the state of the account on its last day.

    The account lines show the balance, what is open, what is overdue and
    the credit the customer has on account.
    """
    pairs = [
        ("Balance", format_amount(summary.balance)),
        ("Open invoices", format_amount(summary.open_total)),
        ("Overdue", format_amount(summary.overdue_total)),
        ("Credit on account", format_amount(summary.unapplied_credit)),
    ]
    return layout.join_sections([[render_statement(statement)], ["Account", *layout.indent(layout.key_value_rows(pairs))]])


def render_statements(statements: Iterable[Statement], separator: str = "\f") -> str:
    """Return many statements as one text, each starting on a new page.

    The pages are joined with the separator, a form feed by default, so a
    printer starts a new sheet for each customer. An empty run gives an empty text.
    """
    return separator.join(render_statement(statement) for statement in statements)


def render_customer_card(customer: Customer) -> str:
    """Return a customer as a card: name and ID, postal address, contact data and what the tier gives.

    Lines for data the customer does not have, such as the email or the VAT ID, are left out.
    """
    heading = [f"{customer.name} ({customer.customer_id})"]
    contact = []
    if customer.email:
        contact.append(f"Email: {customer.email}")
    if customer.vat_id:
        contact.append(f"VAT ID: {customer.vat_id}")
    if customer.tax_exempt:
        contact.append("Tax exempt")
    terms = [
        f"Tier: {customer.tier.value} ({tier_benefits(customer.tier)})",
        f"Credit limit: {format_amount(credit_limit_for(customer))}" + (" (own limit)" if customer.credit_limit is not None else ""),
    ]
    return layout.join_sections([heading, customer.address.format_lines(), contact, terms])
