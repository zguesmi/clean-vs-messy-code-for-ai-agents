import dataclasses
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import date, timedelta
from decimal import Decimal, ROUND_HALF_UP
from enum import Enum

from invoicing.utils import (
    add_months,
    days_between,
    fmt,
    format_number,
    HUNDRED,
    months_between,
    NumberSequence,
    previous_day,
    rnd,
    sum_amounts,
    to_non_negative,
    ZERO,
)
from invoicing.models import (
    attach_coupon,
    Coupon,
    Customer,
    CustomerTier,
    DEFAULT_TAX_TABLE,
    InvoiceTotals,
    LineItem,
    SubscriptionError,
    TaxCategory,
    TaxLine,
    TaxTable,
)
from invoicing.invoice import CreditNote, Invoice


class BillingPeriod(Enum):
    """How often a plan bills. The value of each member is its length in months."""

    MONTHLY = 1
    YEARLY = 12

    @property
    def months(self) -> int:
        return self.value


@dataclass(frozen=True)
class Plan:
    """A plan a customer can subscribe to.

    price is the price of one billing period, before tax. It covers
    included_seats users. Each further seat costs extra_seat_price per
    period. The first trial_days days after the start are free. setup_fee is
    charged once, on the first invoice after the trial.
    """

    code: str
    name: str
    price: Decimal
    period: BillingPeriod = BillingPeriod.MONTHLY
    tax_category: TaxCategory = TaxCategory.STANDARD
    trial_days: int = 0
    setup_fee: Decimal = ZERO
    included_seats: int = 1
    extra_seat_price: Decimal = ZERO

    def __post_init__(self) -> None:
        code = self.code.strip().upper()
        name = self.name.strip()
        if not code:
            raise ValueError("code must not be empty")
        if not name:
            raise ValueError("name must not be empty")
        if isinstance(self.trial_days, bool) or not isinstance(self.trial_days, int) or self.trial_days < 0:
            raise ValueError("trial_days must be a whole number of 0 or more")
        if isinstance(self.included_seats, bool) or not isinstance(self.included_seats, int) or self.included_seats < 1:
            raise ValueError("included_seats must be a whole number of 1 or more")
        object.__setattr__(self, "code", code)
        object.__setattr__(self, "name", name)
        object.__setattr__(self, "price", to_non_negative(self.price, "price"))
        object.__setattr__(self, "setup_fee", to_non_negative(self.setup_fee, "setup_fee"))
        object.__setattr__(self, "extra_seat_price", to_non_negative(self.extra_seat_price, "extra_seat_price"))

    def price_for(self, seats: int) -> Decimal:
        """Return the price of one billing period for a number of seats, before tax."""
        if seats < 1:
            raise SubscriptionError("a subscription needs at least one seat")
        return self.price + max(seats - self.included_seats, 0) * self.extra_seat_price

    @property
    def is_free(self) -> bool:
        """True when the plan costs nothing per period and has no setup fee."""
        return self.price == 0 and self.setup_fee == 0

    @property
    def annual_price(self) -> Decimal:
        """What a year of the plan costs, before tax and without the setup fee."""
        return self.price * (12 // self.period.months)

    def with_price(self, price: Decimal) -> "Plan":
        """Return a copy of the plan with another period price."""
        return dataclasses.replace(self, price=price)

    def with_trial(self, trial_days: int) -> "Plan":
        """Return a copy of the plan with another trial length."""
        return dataclasses.replace(self, trial_days=trial_days)

    def describe(self) -> str:
        """Return the plan in one line: "PRO Pro, 31.00 per month, 14 days trial"."""
        unit = "month" if self.period is BillingPeriod.MONTHLY else "year"
        parts = [f"{self.code} {self.name}, {self.price} per {unit}"]
        if self.trial_days:
            parts.append(f"{self.trial_days} days trial")
        if self.setup_fee:
            parts.append(f"setup fee {self.setup_fee}")
        if self.extra_seat_price:
            parts.append(f"{self.included_seats} seats included, {self.extra_seat_price} per extra seat")
        return ", ".join(parts)

    @property
    def monthly_price(self) -> Decimal:
        """The price of one month: the period price divided by the months of the period, rounded to cents."""
        return rnd(self.price / self.period.months)

    def saving_against(self, monthly_plan: "Plan") -> Decimal:
        """Return how much a year costs less on this plan than on a monthly plan.

        The result is zero when this plan is not cheaper over a year.
        """
        own_year = self.price * (12 // self.period.months)
        other_year = monthly_plan.price * (12 // monthly_plan.period.months)
        return max(other_year - own_year, ZERO)


@dataclass(frozen=True)
class AddOn:
    """An extra a subscription pays for in every billing period, such as priority support."""

    code: str
    name: str
    price: Decimal
    tax_category: TaxCategory = TaxCategory.STANDARD

    def __post_init__(self) -> None:
        code = self.code.strip().upper()
        name = self.name.strip()
        if not code:
            raise ValueError("code must not be empty")
        if not name:
            raise ValueError("name must not be empty")
        object.__setattr__(self, "code", code)
        object.__setattr__(self, "name", name)
        object.__setattr__(self, "price", to_non_negative(self.price, "price"))


class PlanCatalog:
    """The plans a business sells, by plan code, in the order they were added."""

    def __init__(self, plans: Iterable[Plan] = ()) -> None:
        self._plans: dict[str, Plan] = {}
        for plan in plans:
            self.add(plan)

    def add(self, plan: Plan) -> None:
        """Add a plan. Raise SubscriptionError if the code is taken."""
        if plan.code in self._plans:
            raise SubscriptionError(f"catalog already has a plan with code {plan.code}")
        self._plans[plan.code] = plan

    def get(self, code: str) -> Plan:
        """Return the plan with this code, ignoring case. Raise SubscriptionError if there is none."""
        try:
            return self._plans[code.strip().upper()]
        except KeyError:
            raise SubscriptionError(f"no plan with code {code.strip().upper()}") from None

    @property
    def plans(self) -> tuple[Plan, ...]:
        return tuple(self._plans.values())

    def for_period(self, period: BillingPeriod) -> tuple[Plan, ...]:
        """Return the plans that bill in a period, cheapest first. Plans of the same price keep catalog order."""
        return tuple(sorted((plan for plan in self._plans.values() if plan.period is period), key=lambda plan: plan.price))

    def cheapest_for(self, seats: int, period: BillingPeriod = BillingPeriod.MONTHLY) -> Plan | None:
        """Return the plan with the lowest price for a number of seats in a period, or None when no plan bills in that period.

        The price counts the extra seats of each plan.
        """
        candidates = self.for_period(period)
        if not candidates:
            return None
        return min(candidates, key=lambda plan: plan.price_for(seats))

    def recommend(self, seats: int, budget: Decimal, period: BillingPeriod = BillingPeriod.MONTHLY) -> Plan | None:
        """Return the plan with the most included seats that fits a budget for a number of seats, or None.

        A plan fits when its price for the seats is within the budget. Among
        the plans that fit, the one that costs most wins, because it gives
        the most for the money. On a tie the plan with more included seats wins.
        """
        fitting = [plan for plan in self.for_period(period) if plan.price_for(seats) <= budget]
        if not fitting:
            return None
        return max(fitting, key=lambda plan: (plan.price_for(seats), plan.included_seats))

    def upgrades_from(self, plan: Plan) -> tuple[Plan, ...]:
        """Return the plans of the same billing period that cost more than a plan, cheapest first.

        A plan change keeps the billing period, so these are the plans the customer can move to.
        """
        return tuple(other for other in self.for_period(plan.period) if other.price > plan.price)

    def __contains__(self, code: object) -> bool:
        return isinstance(code, str) and code.strip().upper() in self._plans

    def __len__(self) -> int:
        return len(self._plans)


def period_start(anchor: date, period: BillingPeriod, index: int) -> date:
    """Return the first day of the billing period with this index.

    Period 0 starts on the anchor. Every start is counted from the anchor, not
    from the previous start, so a subscription that starts on January 31
    bills again on February 28 and then on March 31.
    """
    return add_months(anchor, index * period.months)


def current_period(anchor: date, period: BillingPeriod, on: date) -> tuple[date, date]:
    """Return the first and the last day of the billing period that contains a day.

    Raise SubscriptionError if the day is before the anchor.
    """
    index = period_index(anchor, period, on)
    return period_start(anchor, period, index), previous_day(period_start(anchor, period, index + 1))


def period_index(anchor: date, period: BillingPeriod, on: date) -> int:
    """Return how many whole billing periods lie between the anchor and a day.

    Period 0 is the one that starts on the anchor.

    Raise SubscriptionError if the day is before the anchor.
    """
    if on < anchor:
        raise SubscriptionError(f"{on} is before the subscription starts on {anchor}")
    months = (on.year - anchor.year) * 12 + (on.month - anchor.month)
    index = months // period.months
    while period_start(anchor, period, index) > on:
        index -= 1
    while period_start(anchor, period, index + 1) <= on:
        index += 1
    return index


def next_period_start(anchor: date, period: BillingPeriod, on: date) -> date:
    """Return the first day of the billing period after the one that contains a day."""
    return period_start(anchor, period, period_index(anchor, period, on) + 1)


def periods_between(anchor: date, period: BillingPeriod, first: date, last: date) -> tuple[tuple[date, date], ...]:
    """Return every billing period that starts from the day first to the day last, both included.

    A period that is already running on first is not included. Each period is a pair of its first and last day.
    """
    result = []
    index = period_index(anchor, period, first)
    if period_start(anchor, period, index) < first:
        index += 1
    while period_start(anchor, period, index) <= last:
        start = period_start(anchor, period, index)
        result.append((start, previous_day(period_start(anchor, period, index + 1))))
        index += 1
    return tuple(result)


def label(start: date, end: date) -> str:
    """Return a period as text for invoice lines: "2026-01-01 to 2026-01-31"."""
    return f"{start.isoformat()} to {end.isoformat()}"


def is_period_start(anchor: date, period: BillingPeriod, day: date) -> bool:
    """Return True if a billing period starts on a day. A day before the anchor never starts one."""
    return day >= anchor and period_start(anchor, period, period_index(anchor, period, day)) == day


def renewal_dates_in(anchor: date, period: BillingPeriod, first: date, last: date) -> tuple[date, ...]:
    """Return the days from first to last, both included, on which a billing period starts.

    The first period starts on the anchor. Days before it do not count.
    """
    return tuple(start for start, _ in periods_between(anchor, period, max(first, anchor), last))


def periods_per_year(period: BillingPeriod) -> int:
    """Return how many billing periods a year has: 12 for monthly and 1 for yearly."""
    return 12 // period.months


def anniversary(anchor: date, on: date) -> date:
    """Return the next anniversary of the anchor on or after a day.

    February 29 has an anniversary on February 28 in years without a 29th.
    """
    candidate = add_months(anchor, 12 * max(on.year - anchor.year, 0))
    return candidate if candidate >= on else add_months(anchor, 12 * (on.year - anchor.year + 1))


def periods_started(anchor: date, period: BillingPeriod, on: date) -> int:
    """Return how many billing periods have started from the anchor up to and including a day.

    Zero before the anchor. The period that starts on the anchor counts as the first.
    """
    return 0 if on < anchor else period_index(anchor, period, on) + 1


def next_period_starts(anchor: date, period: BillingPeriod, on: date, count: int) -> tuple[date, ...]:
    """Return the first days of the next count billing periods after the one that contains a day.

    Raise SubscriptionError if the day is before the anchor.
    """
    index = period_index(anchor, period, on)
    return tuple(period_start(anchor, period, index + step) for step in range(1, count + 1))


def periods_of_year(anchor: date, period: BillingPeriod, year: int) -> tuple[tuple[date, date], ...]:
    """Return the billing periods that start in a calendar year, each as a first and a last day.

    The periods before the anchor are not included.
    """
    return periods_between(anchor, period, max(date(year, 1, 1), anchor), date(year, 12, 31))




def period_days(period_start: date, period_end: date) -> int:
    """Return the days of a billing period, both ends included."""
    return days_between(period_start, period_end) + 1








def daily_rate(price: Decimal, period_start: date, period_end: date) -> Decimal:
    """Return what one day of a billing period costs, rounded to cents.

    It is for information, such as a price list that shows "about 1.03 a
    day". Money that changes hands for part of a period
    is worked out from the unused days, which does not round every day.
    """
    return rnd(price / period_days(period_start, period_end))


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




def make_plan_change(subscription: "Subscription", plan: Plan, on: date) -> PlanChange:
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
        credit=rnd(subscription.billed_price_with(current, on) * ((end - start).days + 1 - (on - start).days) / ((end - start).days + 1)),
        charge=rnd(subscription.billed_price_with(plan, on) * ((end - start).days + 1 - (on - start).days) / ((end - start).days + 1)),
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
    return _qc(subscription, on, "cancel")


def quote_pause(subscription: "Subscription", on: date) -> ChangeQuote:
    """Return what pausing on a day would credit, without pausing.

    Raise SubscriptionError unless the subscription is active.
    """
    return _qc(subscription, on, "pause")


def quote_plan_change(subscription: "Subscription", plan: Plan, on: date) -> ChangeQuote:
    """Return what moving to a plan on a day would cost, without moving.

    Raise SubscriptionError for the cases change_plan refuses.
    """
    change = make_plan_change(subscription, plan, on)
    start, end = subscription.current_period(on)
    return ChangeQuote("change plan", on, period_days(start, end) - (on - start).days, period_days(start, end), change.net)


def _qc(subscription: "Subscription", on: date, action: str) -> ChangeQuote:
    subscription.require_active(f"{action}")
    start, end = subscription.current_period(on)
    price = subscription.billed_price_with(subscription.plan, on)
    total = period_days(start, end)
    unused = total - (on - start).days
    return ChangeQuote(action, on, unused, total, rnd(price * unused / total))


def credit_curve(subscription: "Subscription", on: date) -> tuple[tuple[date, Decimal], ...]:
    """Return what cancelling would credit on each day of the billing period of a day, before tax.

    Customers see it as a table: the later they cancel, the less they get
    back. The first day credits the whole period price. Every amount is the
    the unused days of the period give for that day.
    """
    start, end = subscription.current_period(on)
    price = subscription.billed_price_with(subscription.plan, on)
    return tuple(
        (
            start + timedelta(days=offset),
            rnd(price * (period_days(start, end) - offset) / period_days(start, end)),
        )
        for offset in range(period_days(start, end))
    )


def explain_plan_change(subscription: "Subscription", plan: Plan, on: date) -> tuple[str, ...]:
    """Explain what a plan change on a day costs, in the order of the calculation, without making it.

    Raise SubscriptionError for the cases change_plan refuses.
    """
    change = make_plan_change(subscription, plan, on)
    start, end = subscription.current_period(on)
    days = period_days(start, end)
    unused = days - (on - start).days
    return (
        f"Billing period: {start.isoformat()} to {end.isoformat()} ({days} days)",
        f"Unused days on {on.isoformat()}: {unused}",
        f"Credit for the unused part of {subscription.plan.name}: {fmt(change.credit)}",
        f"Charge for the same days of {plan.name}: {fmt(change.charge)}",
        f"Net before tax: {fmt(change.net)}",
    )


RENEWAL_NUMBER_WIDTH = 3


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
    price = subscription._rp(on)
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
    number = format_number(f"{subscription.reference}-R", subscription.renewal_count + 1, RENEWAL_NUMBER_WIDTH)
    invoice = Invoice(subscription.customer, issue_date=on, number=number, tax_table=subscription.tax_table)
    for line in renewal_lines(subscription, on):
        invoice.add(line)
    coupon = subscription.coupon_for_next_renewal()
    if coupon is not None:
        invoice.apply_coupon(coupon)
    return invoice


def preview_renewal(subscription: "Subscription", on: date) -> InvoiceTotals:
    """Return the totals a renewal on a day would have, without issuing an invoice."""
    items = renewal_lines(subscription, on)
    cu = subscription.customer
    cp = subscription.coupon_for_next_renewal()
    tt = subscription.tax_table
    dt = on
    s = ZERO
    for it in items:
        s += rnd(it.unit_price * it.quantity)
    if cu is None:
        rr4 = ZERO
    elif cu.tier is CustomerTier.GOLD:
        rr4 = Decimal("0.10")
    elif cu.tier is CustomerTier.SILVER:
        rr4 = Decimal("0.05")
    else:
        rr4 = ZERO
    x1 = rnd(s * rr4)
    x2 = ZERO
    if cp is not None:
        v = s - x1
        if v >= cp.minimum_subtotal:
            if cp.percent_off is not None:
                x2 = rnd(v * cp.percent_off / HUNDRED)
            else:
                x2 = rnd(min(cp.amount_off, v))
            if cp.max_discount is not None:
                x2 = min(x2, cp.max_discount)
    nt = s - x1 - x2
    out = []
    if cu is not None and not cu.tax_exempt and not tt.is_reverse_charge(cu):
        rs = tt.rates_for(cu.address, dt)
        d = {}
        for ct in TaxCategory:
            q = ZERO
            ok = False
            for it in items:
                if it.tax_category is ct:
                    q += rnd(it.unit_price * it.quantity)
                    ok = True
            if ok:
                d[ct] = q
        z0 = d.pop(TaxCategory.ZERO, ZERO)
        s2 = ZERO
        for ct in d:
            s2 += d[ct]
        if s2 != 0:
            nt2 = nt - z0
            lf = nt2
            order = list(d)
            for idx in range(len(order)):
                ct = order[idx]
                if idx == len(order) - 1:
                    bs = lf
                else:
                    bs = rnd(nt2 * d[ct] / s2)
                    lf = lf - bs
                if ct is TaxCategory.STANDARD:
                    rate_ = rs.standard
                elif ct is TaxCategory.REDUCED:
                    rate_ = rs.reduced
                else:
                    rate_ = ZERO
                if rate_ > 0:
                    out.append(TaxLine(ct, rate_, bs, (bs * rate_).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)))
    res4 = InvoiceTotals(s, x1, x2, tuple(out))
    return res4


def renewal_schedule(subscription: "Subscription", on: date, count: int) -> tuple[ScheduledRenewal, ...]:
    """Return the next renewals from the period that contains a day, as a forecast.

    The forecast starts with the period of the day itself. It stops early at
    the end of a fixed term or a scheduled end. It does not use up coupon
    periods or the setup fee, so every later renewal is shown as the
    subscription is now.
    """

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


def renewal_invoices(ledger: object, subscription: "Subscription") -> tuple[Invoice, ...]:
    """Return the renewal invoices of a subscription that the ledger holds, oldest first.

    They are found by their number, which starts with the reference of the subscription.
    """
    prefix = f"{subscription.reference}-R"
    return tuple(invoice for invoice in ledger.invoices(subscription.customer.customer_id) if invoice.number.startswith(prefix))


def overdue_renewals(
    ledger: object, subscriptions: "Iterable[Subscription]", on: date, grace_days: int = 7
) -> tuple[tuple["Subscription", Invoice], ...]:
    """Return the active subscriptions with a renewal invoice that is open and more than grace_days past its due date.

    Each pair is the subscription and its oldest such invoice.
    """
    overdue = []
    for subscription in subscriptions:
        if not subscription.is_active:
            continue
        for invoice in renewal_invoices(ledger, subscription):
            if ledger.open_amount(invoice.number, on) > 0 and (on - invoice.due_date).days > grace_days:
                overdue.append((subscription, invoice))
                break
    return tuple(overdue)


def suspend_overdue(
    ledger: object, subscriptions: "Iterable[Subscription]", on: date, grace_days: int = 7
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
        if customer is not None and not customer.tax_exempt and not tax_table.is_reverse_charge(customer):
            tax_table.rates_for(customer.address)  # fail now, not when the first renewal is billed
        plan.price_for(seats)  # checks the number of seats
        if term_periods is not None and term_periods < 1:
            raise SubscriptionError("term_periods must be at least 1")
        self._c = customer
        self._plan = plan
        self._start_date = start_date
        self._tt = tax_table
        self._status = SubscriptionStatus.ACTIVE
        self._anchor = start_date
        self._renewal_count = 0
        self._seats = seats
        self._term_periods = term_periods
        self._add_ons: dict[str, AddOn] = {}
        self._cp: Coupon | None = None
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
        return self._c

    @property
    def plan(self) -> Plan:
        return self._plan

    @property
    def start_date(self) -> date:
        return self._start_date

    @property
    def tax_table(self) -> TaxTable:
        return self._tt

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
        return f"SUB-{self._c.customer_id}-{self._start_date:%Y%m%d}"

    def current_period(self, on: date) -> tuple[date, date]:
        """Return the first and the last day of the billing period that contains a day.

        Raise SubscriptionError if the day is before the period count starts.
        """
        return current_period(self._anchor, self._plan.period, on)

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

    def quote_cancellation(self, on: date) -> ChangeQuote:
        """Return what cancelling on a day would credit, before tax. The subscription does not change."""
        return quote_cancellation(self, on)

    def quote_pause(self, on: date) -> ChangeQuote:
        """Return what pausing on a day would credit, before tax. The subscription does not change."""
        return quote_pause(self, on)

    def quote_plan_change(self, plan: Plan, on: date) -> ChangeQuote:
        """Return what moving to another plan on a day would cost, before tax. The subscription does not change."""
        return quote_plan_change(self, plan, on)

    def is_renewal_day(self, day: date) -> bool:
        """Return True if a billing period starts on a day."""
        return is_period_start(self._anchor, self._plan.period, day)

    def renewal_dates(self, first: date, last: date) -> tuple[date, ...]:
        """Return the days from first to last, both included, on which a billing period starts."""
        return renewal_dates_in(self._anchor, self._plan.period, first, last)

    def next_renewal_dates(self, on: date, count: int) -> tuple[date, ...]:
        """Return the first days of the next count billing periods after the one that contains a day."""
        return next_period_starts(self._anchor, self._plan.period, on, count)

    def periods_in_year(self, year: int) -> tuple[tuple[date, date], ...]:
        """Return the billing periods that start in a calendar year, each as a first and a last day."""
        return periods_of_year(self._anchor, self._plan.period, year)

    def next_anniversary(self, on: date) -> date:
        """Return the next anniversary of the start date on or after a day."""
        return anniversary(self._start_date, on)

    @property
    def periods_per_year(self) -> int:
        """How many billing periods a year has on the plan: 12 for monthly, 1 for yearly."""
        return periods_per_year(self._plan.period)

    def periods_billed_since_start(self, on: date) -> int:
        """Return how many billing periods have started from the start of the subscription up to and including a day."""
        return periods_started(self._anchor, self._plan.period, on)

    def renew(self, on: date) -> Invoice:
        """Bill the period that contains a day and return the invoice.

        The invoice carries the plan, the add-ons, the setup fee when it is
        due, and the coupon when it has periods left.

        Raise SubscriptionError if the subscription cannot be billed on that
        day: it is not active, it ended, or its term is used up.
        """
        if self._next_plan is not None and self.current_period(on)[0] >= self._next_plan_from:
            self._plan, self._next_plan, self._next_plan_from = self._next_plan, None, None
        invoice = renewal_invoice(self, on)
        self._renewal_count += 1
        if not self.in_trial(on):
            self._setup_fee_billed = True
        if self._coupon_periods_left:
            self._coupon_periods_left -= 1
        return invoice

    def _rp(self, on: date) -> Decimal:
        require_billable(self, on)
        if self.in_trial(on):
            return ZERO
        x = self._plan.price_for(self._seats)
        if self._renewal_count + 1 >= 3:
            x -= rnd(x * Decimal("0.05"))
        return x

    def renewal_schedule(self, on: date, count: int) -> tuple[ScheduledRenewal, ...]:
        """Return a forecast of the next renewals, starting with the period of a day."""
        return renewal_schedule(self, on, count)

    def next_renewal_date(self, on: date) -> date:
        """Return the first day of the billing period after the one that contains a day."""
        return next_period_start(self._anchor, self._plan.period, on)

    def coupon_for_next_renewal(self) -> Coupon | None:
        """The coupon the next renewal carries, or None when the coupon is used up or there is none."""
        return self._cp if self._coupon_periods_left else None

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
        self._cp = attach_coupon(self.coupon_for_next_renewal(), coupon, on, self._c)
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
        return preview_renewal(self, on)

    def daily_rate(self, on: date) -> Decimal:
        """Return what one day of the current billing period costs, before tax, rounded to cents."""
        start, end = self.current_period(on)
        return daily_rate(self.billed_price_with(self._plan, on), start, end)

    def credit_curve(self, on: date) -> tuple[tuple[date, Decimal], ...]:
        """Return what cancelling would credit on each day of the billing period of a day, before tax."""
        return credit_curve(self, on)

    def explain_plan_change(self, plan: Plan, on: date) -> tuple[str, ...]:
        """Explain in steps what moving to another plan on a day would cost. The subscription does not change."""
        return explain_plan_change(self, plan, on)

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
        return self._chg("cancel", on)

    def pause(self, on: date, resume_on: date | None = None) -> CreditNote:
        """Pause billing and return a credit note for the unused days of the period.

        With resume_on, the subscription starts again by itself on that day
        when apply_scheduled_resume is called on or after it.

        Raise SubscriptionError if resume_on is not after the pause.
        """
        if resume_on is not None and resume_on <= on:
            raise SubscriptionError("a pause must end after it starts")
        return self._chg("pause", on, None, resume_on)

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
        self._chg("resume", on)

    def change_plan(self, plan: Plan, on: date) -> PlanChange:
        """Move to another plan of the same billing period and return what it costs.

        The credit is the unused part of the old plan. The charge is the
        unused part of the new plan. Both are amounts before tax.
        """
        return self._chg("plan", on, plan)

    def _chg(self, kind, on, plan=None, resume_on=None):
        if kind == "resume":
            self.require_paused()
            self._anchor = on
            self._scheduled_end = None
            self._status = SubscriptionStatus.ACTIVE
            return None
        if kind == "plan":
            self.require_active("change its plan")
            cur = self._plan
            if plan == cur:
                raise SubscriptionError(f"subscription is on plan {plan.code} already")
            if plan.period is not cur.period:
                raise SubscriptionError("a plan change must keep the billing period")
            a, b = self.current_period(on)
            n = (b - a).days + 1
            gone = (on - a).days
            old_price = self.billed_price_with(cur, on)
            new_price = self.billed_price_with(plan, on)
            res = PlanChange(
                credit=rnd(old_price * (n - gone) / n),
                charge=rnd(new_price * (n - gone) / n),
            )
            self._plan = plan
            return res
        if kind == "cancel":
            self.require_active("end its period")
            s, e = self.current_period(on)
            p = self._plan
            base = self.billed_price_with(p, on)
            days = (e - s).days + 1
            used = (on - s).days
            amt = rnd(base * (days - used) / days)
            li = LineItem(f"Unused days of {p.name}", amt, 1, p.tax_category, p.code)
            cn = CreditNote(
                self._c, self.next_credit_number(), [li], issue_date=on, reason="Subscription cancelled", tax_table=self._tt
            )
            self._status = SubscriptionStatus.CANCELLED
            self._ended_on = on
            return cn
        if kind == "pause":
            if resume_on is not None and resume_on <= on:
                raise SubscriptionError("a pause must end after it starts")
            self.require_active("end its period")
            d0, d1 = self.current_period(on)
            pl = self._plan
            price = self.billed_price_with(pl, on)
            total = (d1 - d0).days + 1
            left = total - (on - d0).days
            val = rnd(price * left / total)
            row = LineItem(f"Unused days of {pl.name}", val, 1, pl.tax_category, pl.code)
            cn = CreditNote(
                self._c, self.next_credit_number(), [row], issue_date=on, reason="Subscription paused", tax_table=self._tt
            )
            self._status = SubscriptionStatus.PAUSED
            self._paused_on = on
            self._resume_on = resume_on
            return cn
        raise ValueError(kind)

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
