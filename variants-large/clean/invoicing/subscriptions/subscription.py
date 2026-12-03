"""The subscription: a customer on a plan, billed in periods."""

from datetime import date
from enum import Enum

from invoicing.core.errors import SubscriptionError
from invoicing.core.numbering import NumberSequence
from invoicing.credit_notes.credit_note import CreditNote
from invoicing.customers.customer import Customer
from invoicing.documents.totals import InvoiceTotals
from invoicing.invoices.invoice import Invoice
from invoicing.subscriptions import changes, periods, renewal
from invoicing.subscriptions.changes import PlanChange
from invoicing.subscriptions.plan import Plan
from invoicing.tax.jurisdictions import DEFAULT_TAX_TABLE
from invoicing.tax.table import TaxTable
from invoicing.tax.taxable import tax_rates_for


class SubscriptionStatus(Enum):
    """Whether a subscription bills.

    Only an ACTIVE subscription bills. A PAUSED one waits for resume. A
    CANCELLED one is over.
    """

    ACTIVE = "active"
    PAUSED = "paused"
    CANCELLED = "cancelled"


class Subscription:
    """A customer on a plan.

    The first billing period starts on start_date. Later periods follow it
    one after the other, each as long as the plan period. renew() bills the
    period of a day. cancel(), pause() and change_plan() end the paid period
    early and give the unused days back as credit.
    """

    def __init__(
        self,
        customer: Customer,
        plan: Plan,
        start_date: date,
        *,
        tax_table: TaxTable = DEFAULT_TAX_TABLE,
    ) -> None:
        tax_rates_for(customer, tax_table)  # fail now, not when the first renewal is billed
        self._customer = customer
        self._plan = plan
        self._start_date = start_date
        self._tax_table = tax_table
        self._status = SubscriptionStatus.ACTIVE
        self._anchor = start_date
        self._renewal_count = 0
        self._credit_numbers = NumberSequence(f"CN-{self.reference}-", width=2)

    @property
    def customer(self) -> Customer:
        return self._customer

    @property
    def plan(self) -> Plan:
        return self._plan

    @property
    def start_date(self) -> date:
        return self._start_date

    @property
    def tax_table(self) -> TaxTable:
        return self._tax_table

    @property
    def status(self) -> SubscriptionStatus:
        return self._status

    @property
    def renewal_count(self) -> int:
        """How many times the subscription has been renewed."""
        return self._renewal_count

    @property
    def reference(self) -> str:
        """A code for this subscription. Numbers of its invoices and credit notes start with it."""
        return f"SUB-{self._customer.customer_id}-{self._start_date:%Y%m%d}"

    def current_period(self, on: date) -> tuple[date, date]:
        """Return the first and the last day of the billing period that contains a day.

        Raise SubscriptionError if the day is before the period count starts.
        """
        return periods.current_period(self._anchor, self._plan.period, on)

    def renew(self, on: date) -> Invoice:
        """Bill the period that contains a day and return the invoice.

        Raise SubscriptionError if the subscription is not active on that day.
        """
        invoice = renewal.renewal_invoice(self, on)
        self._renewal_count += 1
        return invoice

    def preview_renewal(self, on: date) -> InvoiceTotals:
        """Return the totals a renewal on a day would have. The subscription does not change."""
        return renewal.preview_renewal(self, on)

    def cancel(self, on: date) -> CreditNote:
        """End the subscription and return a credit note for the unused days of the period."""
        credit_note = changes.credit_unused_days(self, on, "Subscription cancelled")
        self._status = SubscriptionStatus.CANCELLED
        return credit_note

    def pause(self, on: date) -> CreditNote:
        """Pause billing and return a credit note for the unused days of the period."""
        credit_note = changes.credit_unused_days(self, on, "Subscription paused")
        self._status = SubscriptionStatus.PAUSED
        return credit_note

    def resume(self, on: date) -> None:
        """Start billing again. A new billing period starts on the given day."""
        self.require_paused()
        self._anchor = on
        self._status = SubscriptionStatus.ACTIVE

    def change_plan(self, plan: Plan, on: date) -> PlanChange:
        """Move to another plan of the same billing period and return what it costs.

        The credit is the unused part of the old plan. The charge is the
        unused part of the new plan. Both are amounts before tax.
        """
        plan_change = changes.plan_change(self, plan, on)
        self._plan = plan
        return plan_change

    def next_credit_number(self) -> str:
        """Return the number for the next credit note of this subscription."""
        return self._credit_numbers.next_number()

    def require_active(self, action: str) -> None:
        """Raise SubscriptionError unless the subscription is active. action names what was attempted."""
        if self._status is not SubscriptionStatus.ACTIVE:
            raise SubscriptionError(f"a {self._status.value} subscription cannot {action}")

    def require_paused(self) -> None:
        """Raise SubscriptionError unless the subscription is paused."""
        if self._status is not SubscriptionStatus.PAUSED:
            raise SubscriptionError(f"a {self._status.value} subscription cannot resume")
