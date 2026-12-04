"""Renewals: what a subscription charges for its next period."""

from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from typing import TYPE_CHECKING

from invoicing.core.errors import SubscriptionError
from invoicing.core.money import ZERO
from invoicing.core.numbering import format_number
from invoicing.documents.line_item import LineItem
from invoicing.documents.totals import InvoiceTotals, calculate_totals
from invoicing.invoices.invoice import Invoice
from invoicing.subscriptions.periods import label

if TYPE_CHECKING:
    from invoicing.discounts.coupons import Coupon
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


def renewal_price(subscription: "Subscription", on: date) -> Decimal:
    """Return the price, before tax, of the plan for the billing period that contains a day.

    The price covers the seats of the subscription. It is zero during the
    trial. Add-ons and the setup fee are separate lines.

    Raise SubscriptionError if the subscription cannot be billed on that day.
    """
    require_billable(subscription, on)
    if subscription.in_trial(on):
        return ZERO
    return subscription.plan.price_for(subscription.seats)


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


def renewal_line(subscription: "Subscription", on: date) -> LineItem:
    """Return the invoice line of the plan for the billing period that contains a day."""
    return renewal_lines(subscription, on)[0]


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
