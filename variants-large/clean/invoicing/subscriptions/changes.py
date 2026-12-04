"""Changes to a subscription: cancel, pause, resume and plan changes.

The functions here check a change and work out its money. The subscription
itself applies the new state afterwards.
"""

from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from typing import TYPE_CHECKING

from invoicing.core.errors import SubscriptionError
from invoicing.credit_notes.credit_note import CreditNote
from invoicing.documents.line_item import LineItem
from invoicing.subscriptions.plan import Plan
from invoicing.subscriptions.proration import unused_amount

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
