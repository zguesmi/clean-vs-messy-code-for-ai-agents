"""Renewals: what a subscription charges for its next period."""

from datetime import date
from decimal import Decimal
from typing import TYPE_CHECKING

from invoicing.core.numbering import format_number
from invoicing.documents.line_item import LineItem
from invoicing.documents.totals import InvoiceTotals, calculate_totals
from invoicing.invoices.invoice import Invoice

if TYPE_CHECKING:
    from invoicing.subscriptions.subscription import Subscription

NUMBER_WIDTH = 3


def renewal_price(subscription: "Subscription", on: date) -> Decimal:
    """Return the price, before tax, of the billing period that contains a day.

    Raise SubscriptionError if the subscription is not active or the day is
    before it starts.
    """
    subscription.require_active("renew")
    subscription.current_period(on)
    return subscription.plan.price


def renewal_line(subscription: "Subscription", on: date) -> LineItem:
    """Return the invoice line for the billing period that contains a day."""
    price = renewal_price(subscription, on)
    start, end = subscription.current_period(on)
    plan = subscription.plan
    return LineItem(f"{plan.name} {start.isoformat()} to {end.isoformat()}", price, 1, plan.tax_category, plan.code)


def renewal_invoice(subscription: "Subscription", on: date) -> Invoice:
    """Return the invoice for the billing period that contains a day."""
    number = format_number(f"{subscription.reference}-R", subscription.renewal_count + 1, NUMBER_WIDTH)
    invoice = Invoice(subscription.customer, issue_date=on, number=number, tax_table=subscription.tax_table)
    invoice.add(renewal_line(subscription, on))
    return invoice


def preview_renewal(subscription: "Subscription", on: date) -> InvoiceTotals:
    """Return the totals a renewal on a day would have, without issuing an invoice."""
    return calculate_totals(
        [renewal_line(subscription, on)], subscription.customer, None, subscription.tax_table, on
    )
