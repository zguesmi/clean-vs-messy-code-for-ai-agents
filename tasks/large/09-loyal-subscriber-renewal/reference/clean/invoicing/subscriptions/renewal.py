"""Renewals: what a subscription charges for its next period."""

from collections.abc import Iterable
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from typing import TYPE_CHECKING

from invoicing.core.errors import SubscriptionError
from invoicing.core.money import ZERO, round_to_cents
from invoicing.core.numbering import format_number
from invoicing.documents.line_item import LineItem
from invoicing.documents.totals import InvoiceTotals, calculate_totals
from invoicing.invoices.invoice import Invoice
from invoicing.payments.balances import is_open
from invoicing.subscriptions.periods import label

if TYPE_CHECKING:
    from invoicing.payments.ledger import Ledger
    from invoicing.subscriptions.subscription import Subscription

NUMBER_WIDTH = 3
SETUP_FEE_SKU_SUFFIX = "-SETUP"


@dataclass(frozen=True)
class ScheduledRenewal:
    """A coming renewal: the period it bills and what it would cost."""

    period_start: date
    period_end: date
    totals: InvoiceTotals


def require_billable(subscription: "Subscription", on: date) -> None:
    """Raise SubscriptionError unless the subscription can be billed on a day.

    It must be active, the day must not be before it starts, the day must not
    be after a scheduled end, and a fixed term must not be used up.
    """
    subscription.require_active("renew")
    subscription.current_period(on)
    if subscription.scheduled_end is not None and on > subscription.scheduled_end:
        raise SubscriptionError(f"subscription ended on {subscription.scheduled_end}")
    term = subscription.term_periods
    if term is not None and subscription.renewal_count >= term:
        raise SubscriptionError(f"the term of {term} periods is over")


# Loyal subscribers get this share off the plan price from this renewal on.
LOYALTY_DISCOUNT_RATE = Decimal("0.05")
LOYALTY_FROM_RENEWAL = 3


def renewal_price(subscription: "Subscription", on: date) -> Decimal:
    """Return the price, before tax, of the plan for the billing period that contains a day.

    The price covers the seats of the subscription. It is zero during the
    trial. From the third renewal on, it is 5% lower. Add-ons and the setup
    fee are separate lines.

    Raise SubscriptionError if the subscription cannot be billed on that day.
    """
    require_billable(subscription, on)
    if subscription.in_trial(on):
        return ZERO
    price = subscription.plan.price_for(subscription.seats)
    if subscription.renewal_count + 1 >= LOYALTY_FROM_RENEWAL:
        price -= round_to_cents(price * LOYALTY_DISCOUNT_RATE)
    return price


def renewal_lines(subscription: "Subscription", on: date) -> list[LineItem]:
    """Return the invoice lines for the billing period that contains a day.

    The first line is the plan. Add-ons follow, then the setup fee if it has
    not been billed. Add-ons and the setup fee are free during the trial.
    """
    price = renewal_price(subscription, on)
    start, end = subscription.current_period(on)
    plan = subscription.plan
    period = label(start, end)
    in_trial = subscription.in_trial(on)
    lines = [
        LineItem(f"{plan.name} {period}" + (" (trial)" if in_trial else ""), price, 1, plan.tax_category, plan.code)
    ]
    if in_trial:
        return lines
    for add_on in subscription.add_ons:
        lines.append(LineItem(f"{add_on.name} {period}", add_on.price, 1, add_on.tax_category, add_on.code))
    if plan.setup_fee and not subscription.setup_fee_billed:
        lines.append(LineItem(f"Setup fee {plan.name}", plan.setup_fee, 1, plan.tax_category, plan.code + SETUP_FEE_SKU_SUFFIX))
    return lines


def renewal_invoice(subscription: "Subscription", on: date) -> Invoice:
    """Return the invoice for the billing period that contains a day.

    A coupon of the subscription is applied while it has periods left.
    """
    number = format_number(f"{subscription.reference}-R", subscription.renewal_count + 1, NUMBER_WIDTH)
    invoice = Invoice(subscription.customer, issue_date=on, number=number, tax_table=subscription.tax_table)
    for line in renewal_lines(subscription, on):
        invoice.add(line)
    coupon = subscription.coupon_for_next_renewal()
    if coupon is not None:
        invoice.apply_coupon(coupon)
    return invoice


def preview_renewal(subscription: "Subscription", on: date) -> InvoiceTotals:
    """Return the totals a renewal on a day would have, without issuing an invoice."""
    return calculate_totals(
        renewal_lines(subscription, on),
        subscription.customer,
        subscription.coupon_for_next_renewal(),
        subscription.tax_table,
        on,
    )


def renewal_schedule(subscription: "Subscription", on: date, count: int) -> tuple[ScheduledRenewal, ...]:
    """Return the next renewals from the period that contains a day, as a forecast.

    The forecast starts with the period of the day itself. It stops early at
    the end of a fixed term or a scheduled end. It does not use up coupon
    periods or the setup fee, so every later renewal is shown as the
    subscription is now.
    """
    from invoicing.subscriptions.periods import next_period_start

    schedule = []
    day = on
    if subscription.term_periods is not None:
        count = min(count, max(subscription.term_periods - subscription.renewal_count, 0))
    for _ in range(count):
        try:
            totals = preview_renewal(subscription, day)
        except SubscriptionError:
            break
        start, end = subscription.current_period(day)
        schedule.append(ScheduledRenewal(start, end, totals))
        day = next_period_start(subscription.anchor, subscription.plan.period, day)
    return tuple(schedule)


def renewal_invoices(ledger: "Ledger", subscription: "Subscription") -> tuple[Invoice, ...]:
    """Return the renewal invoices of a subscription that the ledger holds, oldest first.

    They are found by their number, which starts with the reference of the subscription.
    """
    prefix = f"{subscription.reference}-R"
    return tuple(invoice for invoice in ledger.invoices(subscription.customer.customer_id) if invoice.number.startswith(prefix))


def overdue_renewals(
    ledger: "Ledger", subscriptions: "Iterable[Subscription]", on: date, grace_days: int = 7
) -> tuple[tuple["Subscription", Invoice], ...]:
    """Return the active subscriptions with a renewal invoice that is open and more than grace_days past its due date.

    Each pair is the subscription and its oldest such invoice.
    """
    overdue = []
    for subscription in subscriptions:
        if not subscription.is_active:
            continue
        for invoice in renewal_invoices(ledger, subscription):
            if is_open(ledger.open_amount(invoice.number, on)) and (on - invoice.due_date).days > grace_days:
                overdue.append((subscription, invoice))
                break
    return tuple(overdue)


def suspend_overdue(
    ledger: "Ledger", subscriptions: "Iterable[Subscription]", on: date, grace_days: int = 7
) -> tuple["Subscription", ...]:
    """Suspend every subscription that overdue_renewals finds, and return them."""
    suspended = []
    for subscription, _ in overdue_renewals(ledger, subscriptions, on, grace_days):
        subscription.suspend(on)
        suspended.append(subscription)
    return tuple(suspended)


def renewals_due_soon(subscriptions: "Iterable[Subscription]", on: date, days_ahead: int = 7) -> tuple[tuple["Subscription", date], ...]:
    """Return the active subscriptions that renew within the next days, with the day each one renews.

    A subscription renews on the first day of its next billing period. The
    result is sorted by that day and then by the customer ID. Customers get a notice
    before their card or account is charged.

    Raises:
        ValueError: If days_ahead is below zero.
    """
    if days_ahead < 0:
        raise ValueError("days_ahead must not be negative")
    due = []
    for subscription in subscriptions:
        if not subscription.is_active or on < subscription.start_date:
            continue
        renews_on = subscription.next_renewal_date(on)
        if (renews_on - on).days <= days_ahead:
            due.append((subscription, renews_on))
    return tuple(sorted(due, key=lambda pair: (pair[1], pair[0].customer.customer_id)))
