"""Plain-text rendering of payment reminders."""

from collections.abc import Iterable
from datetime import date, timedelta
from decimal import Decimal

from invoicing.core.money import format_amount
from invoicing.payments.dunning import LevelSummary, NextReminder, Reminder, total_fees
from invoicing.rendering import layout
from invoicing.subscriptions.subscription import Subscription

# The title of each dunning level. Level 3 is the final notice.
LEVEL_TITLES = {
    1: "Payment reminder",
    2: "Second reminder",
    3: "Final notice",
}

# What the letter of each level says after the amounts.
LEVEL_MESSAGES = {
    1: "Our records show that this invoice is still open. Please pay it now if you have not done so already.",
    2: "We have not received payment for this invoice, although we reminded you before. Please pay now.",
    3: "This is the last reminder. If we receive no payment, we will hand the invoice to a collection agency.",
}

# Days a customer gets to pay after a reminder before the next step.
GRACE_DAYS = {1: 14, 2: 14, 3: 7}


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


def render_reminder_letter(reminder: Reminder, sent_on: date) -> str:
    """Return the reminder as a letter: the reminder itself, a message for its level and a payment deadline.

    The deadline is the grace period of the level counted from the day the letter goes out.
    """
    deadline = sent_on + timedelta(days=GRACE_DAYS[reminder.level])
    return layout.join_sections(
        [
            [f"Date: {sent_on.isoformat()}"],
            [render_reminder(reminder)],
            layout.wrap(LEVEL_MESSAGES[reminder.level]),
            [f"Please pay {format_amount(reminder.open_amount + reminder.fee)} by {deadline.isoformat()}."],
        ]
    )


def render_dunning_run(reminders: Iterable[Reminder], on: date) -> str:
    """Return the reminders of a day as one table, with the number of reminders and the fees at the end."""
    reminders = list(reminders)
    if not reminders:
        return layout.join_sections([[f"Dunning run on {on.isoformat()}"], ["No reminders due"]])
    rows = [
        [r.invoice_number, r.customer_id, str(r.level), str(r.days_overdue), format_amount(r.open_amount), format_amount(r.fee)]
        for r in reminders
    ]
    table = layout.table(["Invoice", "Customer", "Level", "Days", "Open", "Fee"], rows, right_aligned={2, 3, 4, 5})
    summary = [f"{layout.plural(len(reminders), 'reminder')}, fees {format_amount(total_fees(reminders))}"]
    return layout.join_sections([[f"Dunning run on {on.isoformat()}"], table, summary])


def render_next_reminder(next_step: NextReminder | None) -> str:
    """Return when an invoice reaches its next dunning level, or say that it is at the last level."""
    if next_step is None:
        return "Invoice is at the last dunning level"
    return (
        f"Invoice {next_step.invoice_number} reaches level {next_step.level} ({LEVEL_TITLES[next_step.level].lower()}) "
        f"on {next_step.starts_on.isoformat()}, in {layout.plural(next_step.days_to_go, 'day')}"
    )


def render_dunning_summary(summaries: Iterable[LevelSummary], on: date) -> str:
    """Return the reminders of a day by level as a table: how many, what is open on them and the fees."""
    summaries = list(summaries)
    rows = [
        [f"{s.level} {LEVEL_TITLES[s.level]}", str(s.reminders), format_amount(s.open_amount), format_amount(s.fees)]
        for s in summaries
    ]
    rows.append(["Total", str(sum(s.reminders for s in summaries)), format_amount(sum((s.open_amount for s in summaries), Decimal("0.00"))), format_amount(sum((s.fees for s in summaries), Decimal("0.00")))])
    return layout.join_sections([[f"Dunning on {on.isoformat()}"], layout.table(["Level", "Reminders", "Open", "Fees"], rows, right_aligned={1, 2, 3})])


def render_reminder_email(reminder: Reminder, customer_name: str, sent_on: date) -> str:
    """Return a reminder as an email: a subject line, a blank line and the body.

    The body greets the customer by name, gives the amounts, the message of
    the level and the day by which to pay.
    """
    deadline = sent_on + timedelta(days=GRACE_DAYS[reminder.level])
    subject = f"Subject: {LEVEL_TITLES[reminder.level]}: invoice {reminder.invoice_number}"
    due_now = reminder.open_amount + reminder.fee
    body = [
        f"Dear {customer_name},",
        "",
        f"Invoice {reminder.invoice_number} is {layout.plural(reminder.days_overdue, 'day')} overdue.",
        f"Open amount: {format_amount(reminder.open_amount)}",
    ]
    if reminder.fee:
        body.append(f"Reminder fee: {format_amount(reminder.fee)}")
    body += ["", *layout.wrap(LEVEL_MESSAGES[reminder.level]), "", f"Please pay {format_amount(due_now)} by {deadline.isoformat()}."]
    return "\n".join([subject, "", *body])


def render_renewal_notice(subscription: Subscription, renews_on: date) -> str:
    """Return the notice that tells a customer a subscription will bill soon.

    It names the plan, the day and what the renewal costs, with the tax of
    the customer.
    """
    totals = subscription.preview_renewal(renews_on)
    lines = [
        f"Your {subscription.plan.name} subscription renews on {renews_on.isoformat()}.",
        layout.summary_row("Price before tax", totals.subtotal),
    ]
    if totals.discount_total:
        lines.append(layout.summary_row("Discounts", -totals.discount_total))
    if totals.tax:
        lines.append(layout.summary_row("Tax", totals.tax))
    lines.append(layout.summary_row("Total", totals.total))
    return "\n".join(lines)


def render_reminder_letters(reminders: Iterable[Reminder], sent_on: date, separator: str = "\f") -> str:
    """Return the letters of many reminders as one text, each on a new page. No reminders give an empty text."""
    return separator.join(render_reminder_letter(reminder, sent_on) for reminder in reminders)
