"""Plain-text rendering of a payment reminder."""

from invoicing.payments.dunning import Reminder
from invoicing.rendering import layout

# The title of each dunning level. Level 3 is the final notice.
LEVEL_TITLES = {
    1: "Payment reminder",
    2: "Second reminder",
    3: "Final notice",
}


def render_reminder(reminder: Reminder) -> str:
    """Return the reminder as text: title, invoice, days overdue, then the amounts.

    The amount due now is the open amount plus the fee of the level.
    """
    header = [
        f"{LEVEL_TITLES[reminder.level]} for invoice {reminder.invoice_number}",
        f"Customer: {reminder.customer_id}",
        f"Days overdue: {reminder.days_overdue}",
    ]
    amounts = [
        layout.summary_row("Open amount", reminder.open_amount),
        layout.summary_row("Reminder fee", reminder.fee),
        layout.summary_row("Amount due now", reminder.open_amount + reminder.fee),
    ]
    return layout.join_sections([header, amounts])
