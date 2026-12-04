"""Changes to a subscription: cancel, pause, resume and plan changes.

The functions here check a change and work out its money. The subscription
itself applies the new state afterwards.
"""

from dataclasses import dataclass
from datetime import date, timedelta
from decimal import Decimal
from typing import TYPE_CHECKING

from invoicing.core.errors import SubscriptionError
from invoicing.core.money import format_amount
from invoicing.credit_notes.credit_note import CreditNote
from invoicing.documents.line_item import LineItem
from invoicing.subscriptions.plan import Plan
from invoicing.subscriptions.proration import days_used, period_days, unused_amount

if TYPE_CHECKING:
    from invoicing.subscriptions.subscription import Subscription


@dataclass(frozen=True)
class PlanChange:
    """What a plan change costs, before tax.

    credit is the unused part of the old plan. charge is the unused part of
    the new plan. net is what the customer pays extra: charge minus credit.
    It is negative when the new plan is cheaper.
    """

    credit: Decimal
    charge: Decimal

    @property
    def net(self) -> Decimal:
        return self.charge - self.credit

    @property
    def is_upgrade(self) -> bool:
        """True when the customer pays extra for the rest of the period."""
        return self.net > 0

    @property
    def is_downgrade(self) -> bool:
        """True when the customer gets money back for the rest of the period."""
        return self.net < 0


def credit_unused_days(subscription: "Subscription", on: date, reason: str) -> CreditNote:
    """Return a credit note for the unused days of the period that contains a day.

    Cancel and pause use it. The note has one line with the unused amount.
    The amount is before tax. The note adds tax and tier discount like any
    other credit note. During the trial nothing was billed, so the amount is zero.

    Raise SubscriptionError unless the subscription is active.
    """
    subscription.require_active("end its period")
    start, end = subscription.current_period(on)
    plan = subscription.plan
    amount = unused_amount(subscription.billed_price_with(plan, on), start, end, on)
    line = LineItem(f"Unused days of {plan.name}", amount, 1, plan.tax_category, plan.code)
    return CreditNote(
        subscription.customer,
        subscription.next_credit_number(),
        [line],
        issue_date=on,
        reason=reason,
        tax_table=subscription.tax_table,
    )


def plan_change(subscription: "Subscription", plan: Plan, on: date) -> PlanChange:
    """Return the cost of moving a subscription to another plan on a day.

    Raises:
        SubscriptionError: If the subscription is not active, the plan is the
            current plan, or the plan bills in another period.
    """
    subscription.require_active("change its plan")
    current = subscription.plan
    if plan == current:
        raise SubscriptionError(f"subscription is on plan {plan.code} already")
    if plan.period is not current.period:
        raise SubscriptionError("a plan change must keep the billing period")
    start, end = subscription.current_period(on)
    return PlanChange(
        credit=unused_amount(subscription.billed_price_with(current, on), start, end, on),
        charge=unused_amount(subscription.billed_price_with(plan, on), start, end, on),
    )


@dataclass(frozen=True)
class ChangeQuote:
    """What a change would cost or give back on a day, worked out without making it.

    amount is the money before tax: the credit for cancel and pause, and
    PlanChange.net for a plan change, which is negative when the customer
    gets money back.
    """

    action: str
    on: date
    unused_days: int
    period_days: int
    amount: Decimal


def quote_cancellation(subscription: "Subscription", on: date) -> ChangeQuote:
    """Return what cancelling on a day would credit, without cancelling.

    Raise SubscriptionError unless the subscription is active.
    """
    return _quote_credit(subscription, on, "cancel")


def quote_pause(subscription: "Subscription", on: date) -> ChangeQuote:
    """Return what pausing on a day would credit, without pausing.

    Raise SubscriptionError unless the subscription is active.
    """
    return _quote_credit(subscription, on, "pause")


def quote_plan_change(subscription: "Subscription", plan: Plan, on: date) -> ChangeQuote:
    """Return what moving to a plan on a day would cost, without moving.

    Raise SubscriptionError for the cases plan_change refuses.
    """
    change = plan_change(subscription, plan, on)
    start, end = subscription.current_period(on)
    return ChangeQuote("change plan", on, _unused_days(start, end, on), period_days(start, end), change.net)


def _quote_credit(subscription: "Subscription", on: date, action: str) -> ChangeQuote:
    subscription.require_active(f"{action}")
    start, end = subscription.current_period(on)
    amount = unused_amount(subscription.billed_price_with(subscription.plan, on), start, end, on)
    return ChangeQuote(action, on, _unused_days(start, end, on), period_days(start, end), amount)


def _unused_days(start: date, end: date, on: date) -> int:
    return period_days(start, end) - days_used(start, on)


def credit_curve(subscription: "Subscription", on: date) -> tuple[tuple[date, Decimal], ...]:
    """Return what cancelling would credit on each day of the billing period of a day, before tax.

    Customers see it as a table: the later they cancel, the less they get
    back. The first day credits the whole period price. Every amount is the
    one unused_amount gives for that day.
    """
    start, end = subscription.current_period(on)
    price = subscription.billed_price_with(subscription.plan, on)
    return tuple(
        (start + timedelta(days=offset), unused_amount(price, start, end, start + timedelta(days=offset)))
        for offset in range(period_days(start, end))
    )


def explain_plan_change(subscription: "Subscription", plan: Plan, on: date) -> tuple[str, ...]:
    """Explain what a plan change on a day costs, in the order of the calculation, without making it.

    Raise SubscriptionError for the cases plan_change refuses.
    """
    change = plan_change(subscription, plan, on)
    start, end = subscription.current_period(on)
    days = period_days(start, end)
    unused = days - days_used(start, on)
    return (
        f"Billing period: {start.isoformat()} to {end.isoformat()} ({days} days)",
        f"Unused days on {on.isoformat()}: {unused}",
        f"Credit for the unused part of {subscription.plan.name}: {format_amount(change.credit)}",
        f"Charge for the same days of {plan.name}: {format_amount(change.charge)}",
        f"Net before tax: {format_amount(change.net)}",
    )
