"""The subscription: a customer on a plan, billed in periods."""

from dataclasses import dataclass
from datetime import date, timedelta
from decimal import Decimal
from enum import Enum

from invoicing.core.dates import months_between
from invoicing.core.errors import SubscriptionError
from invoicing.core.money import sum_amounts
from invoicing.core.numbering import NumberSequence
from invoicing.credit_notes.credit_note import CreditNote
from invoicing.customers.customer import Customer
from invoicing.discounts.coupons import Coupon, attach_coupon
from invoicing.documents.totals import InvoiceTotals
from invoicing.invoices.invoice import Invoice
from invoicing.subscriptions import changes, periods, proration, renewal
from invoicing.subscriptions.changes import PlanChange
from invoicing.subscriptions.plan import AddOn, Plan
from invoicing.subscriptions.renewal import ScheduledRenewal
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


@dataclass(frozen=True)
class SubscriptionOverview:
    """The state of a subscription on one day. period_price is the price of one billing period before tax."""

    reference: str
    status: SubscriptionStatus
    plan_code: str
    seats: int
    add_on_codes: tuple[str, ...]
    period_start: date
    period_end: date
    next_renewal: date
    renewals: int
    in_trial: bool
    period_price: Decimal
    scheduled_end: date | None


class Subscription:
    """A customer on a plan.

    The first billing period starts on start_date. Later periods follow it
    one after the other, each as long as the plan period. renew() bills the
    period of a day. cancel(), pause() and change_plan() end the paid period
    early and give the unused days back as credit.

    The subscription has a number of seats, and add-ons that bill in every
    period. A change of seats or add-ons counts from the next renewal on.
    A subscription can have a fixed term of term_periods billing periods:
    after that many renewals it cannot be billed. A coupon takes money off
    the next renewals.
    """

    def __init__(
        self,
        customer: Customer,
        plan: Plan,
        start_date: date,
        *,
        tax_table: TaxTable = DEFAULT_TAX_TABLE,
        seats: int = 1,
        term_periods: int | None = None,
    ) -> None:
        tax_rates_for(customer, tax_table)  # fail now, not when the first renewal is billed
        plan.price_for(seats)  # checks the number of seats
        if term_periods is not None and term_periods < 1:
            raise SubscriptionError("term_periods must be at least 1")
        self._customer = customer
        self._plan = plan
        self._start_date = start_date
        self._tax_table = tax_table
        self._status = SubscriptionStatus.ACTIVE
        self._anchor = start_date
        self._renewal_count = 0
        self._seats = seats
        self._term_periods = term_periods
        self._add_ons: dict[str, AddOn] = {}
        self._coupon: Coupon | None = None
        self._coupon_periods_left = 0
        self._scheduled_end: date | None = None
        self._setup_fee_billed = False
        self._ended_on: date | None = None
        self._next_plan: Plan | None = None
        self._next_plan_from: date | None = None
        self._paused_on: date | None = None
        self._resume_on: date | None = None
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
    def is_active(self) -> bool:
        """True while the subscription bills: it is not paused and not cancelled."""
        return self._status is SubscriptionStatus.ACTIVE

    @property
    def seats(self) -> int:
        return self._seats

    @property
    def term_periods(self) -> int | None:
        return self._term_periods

    @property
    def anchor(self) -> date:
        """The day the current billing periods are counted from. It moves when a paused subscription resumes."""
        return self._anchor

    @property
    def add_ons(self) -> tuple[AddOn, ...]:
        return tuple(self._add_ons.values())

    @property
    def scheduled_end(self) -> date | None:
        """The last day of the subscription when it ends at the end of its period, else None."""
        return self._scheduled_end

    @property
    def ended_on(self) -> date | None:
        """The day the subscription was cancelled, or None while it was not."""
        return self._ended_on

    @property
    def setup_fee_billed(self) -> bool:
        return self._setup_fee_billed

    @property
    def trial_ends_on(self) -> date:
        """The first day after the free trial. It is the start date when the plan has no trial."""
        return self._start_date + timedelta(days=self._plan.trial_days)

    def in_trial(self, on: date) -> bool:
        """Return True if a day is inside the free trial: from the start up to the trial end, without it."""
        return self._start_date <= on < self.trial_ends_on

    @property
    def period_price(self) -> Decimal:
        """The price of one billing period before tax: the plan with its seats, plus the add-ons."""
        return self.price_with(self._plan)

    def price_with(self, plan: Plan) -> Decimal:
        """Return the price of one billing period on a plan, with the seats and add-ons of this subscription."""
        return plan.price_for(self._seats) + sum_amounts(add_on.price for add_on in self._add_ons.values())

    def billed_price_with(self, plan: Plan, on: date) -> Decimal:
        """Return what a period on a plan costs on a day: zero during the trial, else price_with."""
        return Decimal("0.00") if self.in_trial(on) else self.price_with(plan)

    def tenure_months(self, on: date) -> int:
        """Return the whole months from the start of the subscription to a day. Zero before the start."""
        return max(months_between(self._start_date, on), 0)

    @property
    def reference(self) -> str:
        """A code for this subscription. Numbers of its invoices and credit notes start with it."""
        return f"SUB-{self._customer.customer_id}-{self._start_date:%Y%m%d}"

    def current_period(self, on: date) -> tuple[date, date]:
        """Return the first and the last day of the billing period that contains a day.

        Raise SubscriptionError if the day is before the period count starts.
        """
        return periods.current_period(self._anchor, self._plan.period, on)

    def summary(self, on: date) -> "SubscriptionOverview":
        """Return the state of the subscription on a day in one record, for support screens and notices.

        Raises:
            SubscriptionError: If the day is before the subscription starts.
        """
        start, end = self.current_period(on)
        return SubscriptionOverview(
            self.reference,
            self._status,
            self._plan.code,
            self._seats,
            tuple(add_on.code for add_on in self._add_ons.values()),
            start,
            end,
            self.next_renewal_date(on),
            self._renewal_count,
            self.in_trial(on),
            self.period_price,
            self._scheduled_end,
        )

    def quote_cancellation(self, on: date) -> changes.ChangeQuote:
        """Return what cancelling on a day would credit, before tax. The subscription does not change."""
        return changes.quote_cancellation(self, on)

    def quote_pause(self, on: date) -> changes.ChangeQuote:
        """Return what pausing on a day would credit, before tax. The subscription does not change."""
        return changes.quote_pause(self, on)

    def quote_plan_change(self, plan: Plan, on: date) -> changes.ChangeQuote:
        """Return what moving to another plan on a day would cost, before tax. The subscription does not change."""
        return changes.quote_plan_change(self, plan, on)

    def is_renewal_day(self, day: date) -> bool:
        """Return True if a billing period starts on a day."""
        return periods.is_period_start(self._anchor, self._plan.period, day)

    def renewal_dates(self, first: date, last: date) -> tuple[date, ...]:
        """Return the days from first to last, both included, on which a billing period starts."""
        return periods.renewal_dates_in(self._anchor, self._plan.period, first, last)

    def next_renewal_dates(self, on: date, count: int) -> tuple[date, ...]:
        """Return the first days of the next count billing periods after the one that contains a day."""
        return periods.next_period_starts(self._anchor, self._plan.period, on, count)

    def periods_in_year(self, year: int) -> tuple[tuple[date, date], ...]:
        """Return the billing periods that start in a calendar year, each as a first and a last day."""
        return periods.periods_of_year(self._anchor, self._plan.period, year)

    def next_anniversary(self, on: date) -> date:
        """Return the next anniversary of the start date on or after a day."""
        return periods.anniversary(self._start_date, on)

    @property
    def periods_per_year(self) -> int:
        """How many billing periods a year has on the plan: 12 for monthly, 1 for yearly."""
        return periods.periods_per_year(self._plan.period)

    def periods_billed_since_start(self, on: date) -> int:
        """Return how many billing periods have started from the start of the subscription up to and including a day."""
        return periods.periods_started(self._anchor, self._plan.period, on)

    def renew(self, on: date) -> Invoice:
        """Bill the period that contains a day and return the invoice.

        The invoice carries the plan, the add-ons, the setup fee when it is
        due, and the coupon when it has periods left.

        Raise SubscriptionError if the subscription cannot be billed on that
        day: it is not active, it ended, or its term is used up.
        """
        if self._next_plan is not None and self.current_period(on)[0] >= self._next_plan_from:
            self._plan, self._next_plan, self._next_plan_from = self._next_plan, None, None
        invoice = renewal.renewal_invoice(self, on)
        self._renewal_count += 1
        if not self.in_trial(on):
            self._setup_fee_billed = True
        if self._coupon_periods_left:
            self._coupon_periods_left -= 1
        return invoice

    def renewal_schedule(self, on: date, count: int) -> tuple[ScheduledRenewal, ...]:
        """Return a forecast of the next renewals, starting with the period of a day."""
        return renewal.renewal_schedule(self, on, count)

    def next_renewal_date(self, on: date) -> date:
        """Return the first day of the billing period after the one that contains a day."""
        return periods.next_period_start(self._anchor, self._plan.period, on)

    def coupon_for_next_renewal(self) -> Coupon | None:
        """The coupon the next renewal carries, or None when the coupon is used up or there is none."""
        return self._coupon if self._coupon_periods_left else None

    def apply_coupon(self, coupon: Coupon, on: date, periods: int = 1) -> None:
        """Give the next renewals a coupon.

        Args:
            coupon: The coupon. It must be valid on the day on and open to the customer.
            on: The day the coupon is applied.
            periods: How many renewals it applies to.

        Raises:
            CouponError: If a coupon is applied already or the coupon is not valid.
            SubscriptionError: If periods is below one.
        """
        if periods < 1:
            raise SubscriptionError("a coupon needs at least one period")
        self._coupon = attach_coupon(self.coupon_for_next_renewal(), coupon, on, self._customer)
        self._coupon_periods_left = periods

    def add_add_on(self, add_on: AddOn) -> None:
        """Add an add-on from the next renewal on. Raise SubscriptionError if it is there already or the subscription is not active."""
        self.require_active("add an add-on")
        if add_on.code in self._add_ons:
            raise SubscriptionError(f"subscription has add-on {add_on.code} already")
        self._add_ons[add_on.code] = add_on

    def remove_add_on(self, code: str) -> None:
        """Remove an add-on from the next renewal on. Raise SubscriptionError if the subscription does not have it."""
        if self._add_ons.pop(code.strip().upper(), None) is None:
            raise SubscriptionError(f"subscription has no add-on {code.strip().upper()}")

    def change_seats(self, seats: int) -> None:
        """Change the number of seats from the next renewal on.

        Raise SubscriptionError if the subscription is not active or seats is below one.
        """
        self.require_active("change its seats")
        self._plan.price_for(seats)  # checks the number of seats
        self._seats = seats

    def schedule_cancellation(self, on: date) -> date:
        """End the subscription when the period of a day ends. Return the last day.

        Nothing is credited, because the customer keeps the service until
        then. Renewals after that day are refused.

        Raise SubscriptionError if the subscription is not active.
        """
        self.require_active("be cancelled")
        self._scheduled_end = self.current_period(on)[1]
        return self._scheduled_end

    def undo_cancellation(self) -> None:
        """Take back a scheduled cancellation. Raise SubscriptionError if none is scheduled."""
        if self._scheduled_end is None:
            raise SubscriptionError("subscription has no scheduled end")
        self._scheduled_end = None

    def preview_renewal(self, on: date) -> InvoiceTotals:
        """Return the totals a renewal on a day would have. The subscription does not change."""
        return renewal.preview_renewal(self, on)

    def daily_rate(self, on: date) -> Decimal:
        """Return what one day of the current billing period costs, before tax, rounded to cents."""
        start, end = self.current_period(on)
        return proration.daily_rate(self.billed_price_with(self._plan, on), start, end)

    def credit_curve(self, on: date) -> tuple[tuple[date, Decimal], ...]:
        """Return what cancelling would credit on each day of the billing period of a day, before tax."""
        return changes.credit_curve(self, on)

    def explain_plan_change(self, plan: Plan, on: date) -> tuple[str, ...]:
        """Explain in steps what moving to another plan on a day would cost. The subscription does not change."""
        return changes.explain_plan_change(self, plan, on)

    def reactivate(self, on: date, *, within_days: int = 30) -> None:
        """Win back a customer who cancelled recently: the subscription is active again and a new billing period starts on the day.

        Raises:
            SubscriptionError: If the subscription was not cancelled, or it was cancelled more than within_days days ago.
        """
        if self._status is not SubscriptionStatus.CANCELLED or self._ended_on is None:
            raise SubscriptionError(f"a {self._status.value} subscription cannot be reactivated")
        if (on - self._ended_on).days > within_days:
            raise SubscriptionError(f"subscription was cancelled on {self._ended_on}, more than {within_days} days ago")
        self._anchor = on
        self._status = SubscriptionStatus.ACTIVE
        self._ended_on = None
        self._scheduled_end = None

    def cancel(self, on: date) -> CreditNote:
        """End the subscription and return a credit note for the unused days of the period."""
        credit_note = changes.credit_unused_days(self, on, "Subscription cancelled")
        self._status = SubscriptionStatus.CANCELLED
        self._ended_on = on
        return credit_note

    def pause(self, on: date, resume_on: date | None = None) -> CreditNote:
        """Pause billing and return a credit note for the unused days of the period.

        With resume_on, the subscription starts again by itself on that day
        when apply_scheduled_resume is called on or after it.

        Raise SubscriptionError if resume_on is not after the pause.
        """
        if resume_on is not None and resume_on <= on:
            raise SubscriptionError("a pause must end after it starts")
        credit_note = changes.credit_unused_days(self, on, "Subscription paused")
        self._status = SubscriptionStatus.PAUSED
        self._paused_on = on
        self._resume_on = resume_on
        return credit_note

    def suspend(self, on: date) -> None:
        """Stop billing because the customer did not pay. Nothing is credited.

        A suspended subscription is paused. resume() starts it again.

        Raise SubscriptionError unless the subscription is active.
        """
        self.require_active("be suspended")
        self._status = SubscriptionStatus.PAUSED
        self._paused_on = on
        self._resume_on = None

    @property
    def paused_on(self) -> date | None:
        """The day the subscription was paused or suspended, or None while it is not paused."""
        return self._paused_on if self._status is SubscriptionStatus.PAUSED else None

    @property
    def resume_on(self) -> date | None:
        """The day a paused subscription starts again by itself, or None."""
        return self._resume_on if self._status is SubscriptionStatus.PAUSED else None

    def apply_scheduled_resume(self, today: date) -> bool:
        """Start a paused subscription again if its resume day has come. Return True if it did.

        The new billing period starts on the resume day, not on today.
        """
        if self._status is SubscriptionStatus.PAUSED and self._resume_on is not None and self._resume_on <= today:
            self.resume(self._resume_on)
            return True
        return False

    def resume(self, on: date) -> None:
        """Start billing again. A new billing period starts on the given day."""
        self.require_paused()
        self._anchor = on
        self._scheduled_end = None
        self._status = SubscriptionStatus.ACTIVE

    def change_plan(self, plan: Plan, on: date) -> PlanChange:
        """Move to another plan of the same billing period and return what it costs.

        The credit is the unused part of the old plan. The charge is the
        unused part of the new plan. Both are amounts before tax.
        """
        plan_change = changes.plan_change(self, plan, on)
        self._plan = plan
        return plan_change

    @property
    def scheduled_plan(self) -> Plan | None:
        """The plan the subscription moves to at the next renewal, or None."""
        return self._next_plan

    def schedule_plan_change(self, plan: Plan, on: date) -> date:
        """Move to another plan at the start of the next billing period, with no credit and no extra charge.

        Return the first day of the new plan. A renewal of a period that
        starts on or after that day bills the new plan. Use change_plan to
        move at once and settle the unused days.

        Raises:
            SubscriptionError: If the subscription is not active, the plan is the
                current plan, or the plan bills in another period.
        """
        self.require_active("change its plan")
        if plan == self._plan:
            raise SubscriptionError(f"subscription is on plan {plan.code} already")
        if plan.period is not self._plan.period:
            raise SubscriptionError("a plan change must keep the billing period")
        self._next_plan = plan
        self._next_plan_from = self.next_renewal_date(on)
        return self._next_plan_from

    def cancel_scheduled_plan_change(self) -> None:
        """Take back a scheduled plan change. Raise SubscriptionError if none is scheduled."""
        if self._next_plan is None:
            raise SubscriptionError("subscription has no scheduled plan change")
        self._next_plan = None
        self._next_plan_from = None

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
