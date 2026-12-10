from datetime import date
from decimal import Decimal

from invoicing import Address, Customer, CustomerTier, Plan, Subscription, deferred_revenue

# The billing period runs from 1 April to 30 April, 30 days. On 11 April the
# days from 1 to 11 April are used, 11 days, and 19 days are unused. The old
# rule leaves the change day out and counts 20 unused days.
START = date(2026, 4, 1)
CHANGE_DAY = date(2026, 4, 11)
PERIOD_PRICE = Decimal("30.00")
UNUSED_PART = Decimal("19.00")


def _subscription():
    customer = Customer("C-1", "Acme Ltd", Address("DE"), CustomerTier.STANDARD)
    return Subscription(customer, Plan("BASIC", "Basic", PERIOD_PRICE), START)


def test_cancel_counts_the_change_day_as_used():
    note = _subscription().cancel(CHANGE_DAY)

    assert note.totals.subtotal == UNUSED_PART


def test_pause_counts_the_change_day_as_used():
    note = _subscription().pause(CHANGE_DAY)

    assert note.totals.subtotal == UNUSED_PART


def test_plan_change_counts_the_change_day_as_used():
    change = _subscription().change_plan(Plan("PRO", "Pro", Decimal("60.00")), CHANGE_DAY)

    assert (change.credit, change.charge) == (UNUSED_PART, Decimal("38.00"))


def test_deferred_revenue_counts_the_day_as_used():
    assert deferred_revenue([_subscription()], CHANGE_DAY) == UNUSED_PART
