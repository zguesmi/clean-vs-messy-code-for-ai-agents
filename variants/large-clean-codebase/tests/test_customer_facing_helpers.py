from datetime import date
from decimal import Decimal

import pytest

from conftest import make_customer
from invoicing import (
    CreditNote,
    Invoice,
    LineItem,
    Order,
    Plan,
    Product,
    Reminder,
    Subscription,
    SubscriptionError,
    credit_invoice,
    days_early,
    is_overdue,
    payment_delay_days,
    render_credit_note_list,
    render_credit_note_with_invoice,
    render_reminder_email,
)
from ledger_helpers import ledger_with, make_invoice, make_payment

DAY = date(2026, 3, 2)


def test_overdue_needs_money_open_and_a_day_after_the_due_date():
    due = date(2026, 4, 1)

    assert not is_overdue(due, date(2026, 4, 1), Decimal("10.00"))
    assert is_overdue(due, date(2026, 4, 2), Decimal("10.00"))
    assert not is_overdue(due, date(2026, 4, 2), Decimal("0.00"))


def test_payment_delay_and_early_days():
    due = date(2026, 4, 1)

    assert (payment_delay_days(due, date(2026, 4, 11)), payment_delay_days(due, date(2026, 3, 20))) == (10, 0)
    assert (days_early(due, date(2026, 3, 20)), days_early(due, date(2026, 4, 11))) == (12, 0)


def test_ledger_reports_how_late_an_invoice_was_paid():
    ledger = ledger_with(make_invoice("INV-1", "100.00"), make_invoice("INV-2", "50.00"))
    ledger.record_payment(make_payment("100.00", date(2026, 4, 11)))

    assert ledger.late_payment_days("INV-1") == 10
    assert ledger.late_payment_days("INV-2") is None


def test_ledger_reports_zero_late_days_when_paid_in_time():
    ledger = ledger_with(make_invoice("INV-1", "100.00"))
    ledger.record_payment(make_payment("100.00", date(2026, 3, 20)))

    assert ledger.late_payment_days("INV-1") == 0


def test_tax_lines_print_the_same_label_on_every_document():
    invoice = Invoice(make_customer(), issue_date=DAY)
    invoice.add(LineItem("Chair", Decimal("100.00"), 1))

    assert invoice.totals.tax_lines[0].label() == "Tax standard 19% on 100.00"


def test_credit_note_list_and_credit_note_with_invoice():
    invoice = Invoice(make_customer(tax_exempt=True), issue_date=DAY, number="INV-1")
    invoice.add(LineItem("Chair", Decimal("100.00"), 3, sku="CH-01"))
    first = credit_invoice(invoice, [LineItem("Chair", Decimal("100.00"), 1, sku="CH-01")], issue_date=date(2026, 3, 5))
    second = credit_invoice(invoice, [LineItem("Chair", Decimal("100.00"), 1, sku="CH-01")], issue_date=date(2026, 3, 6))

    listing = render_credit_note_list([first, second])
    with_invoice = render_credit_note_with_invoice(second, invoice)

    assert listing.splitlines()[-1].split() == ["Total", "200.00"]
    assert render_credit_note_list([]) == "No credit notes"
    assert with_invoice.startswith("Credit note CN-INV-1-02")
    assert with_invoice.splitlines()[-3:] == ["Invoice INV-1:   300.00", "Credited so far: 200.00", "Left to credit:  100.00"]


def test_reminder_email_has_subject_body_and_deadline():
    reminder = Reminder("INV-1", "C-1", 2, 20, Decimal("100.00"), Decimal("5.00"))

    lines = render_reminder_email(reminder, "Acme Ltd", date(2026, 4, 20)).splitlines()

    assert lines[0] == "Subject: Second reminder: invoice INV-1"
    assert lines[2:6] == ["Dear Acme Ltd,", "", "Invoice INV-1 is 20 days overdue.", "Open amount: 100.00"]
    assert "Reminder fee: 5.00" in lines
    assert lines[-1] == "Please pay 105.00 by 2026-05-04."


def test_reminder_email_without_a_fee_has_no_fee_line():
    reminder = Reminder("INV-1", "C-1", 1, 1, Decimal("100.00"), Decimal("0.00"))

    assert "Reminder fee" not in render_reminder_email(reminder, "Acme", DAY)
    assert "is 1 day overdue." in render_reminder_email(reminder, "Acme", DAY)


PRO = Plan("PRO", "Pro", Decimal("31.00"))
BIG = Plan("BIG", "Big", Decimal("62.00"))


def test_credit_curve_gives_the_credit_for_every_day_of_the_period():
    subscription = Subscription(make_customer(tax_exempt=True), PRO, date(2026, 1, 1))

    curve = subscription.credit_curve(date(2026, 1, 15))

    assert len(curve) == 31
    assert [day for day, _ in curve] == [date(2026, 1, day) for day in range(1, 32)]
    amounts = [amount for _, amount in curve]
    assert amounts[0] <= Decimal("31.00")
    assert amounts == sorted(amounts, reverse=True)
    assert amounts[-1] >= 0
    assert len(set(amounts)) == 31
    assert curve[10][1] == subscription.quote_cancellation(date(2026, 1, 11)).amount


def test_explain_plan_change_lists_the_steps():
    subscription = Subscription(make_customer(tax_exempt=True), PRO, date(2026, 1, 1))

    steps = subscription.explain_plan_change(BIG, date(2026, 1, 11))

    # Pro costs 31.00 for 31 days, 1.00 a day. Big costs twice as much.
    unused = subscription.quote_cancellation(date(2026, 1, 11)).unused_days
    assert steps == (
        "Billing period: 2026-01-01 to 2026-01-31 (31 days)",
        f"Unused days on 2026-01-11: {unused}",
        f"Credit for the unused part of Pro: {unused}.00",
        f"Charge for the same days of Big: {2 * unused}.00",
        f"Net before tax: {unused}.00",
    )
    with pytest.raises(SubscriptionError):
        subscription.explain_plan_change(PRO, date(2026, 1, 11))


def test_renewal_dates_and_periods_of_a_year():
    subscription = Subscription(make_customer(tax_exempt=True), PRO, date(2026, 11, 15))

    assert subscription.next_renewal_dates(date(2026, 11, 20), 3) == (date(2026, 12, 15), date(2027, 1, 15), date(2027, 2, 15))
    assert subscription.periods_in_year(2026) == ((date(2026, 11, 15), date(2026, 12, 14)), (date(2026, 12, 15), date(2027, 1, 14)))
    assert subscription.periods_in_year(2025) == ()


def test_fix_quantities_raises_totals_to_what_the_rules_allow():
    order = Order(make_customer(tax_exempt=True), order_date=DAY)
    order.add_product(Product("BX-06", "Box", Decimal("6.00"), min_order_quantity=6, order_multiple=3), 4)
    order.add_product(Product("PN-01", "Pen", Decimal("1.20")), 3)
    order.add_product(Product("TB-04", "Tube", Decimal("1.00"), order_multiple=4), 8)

    changed = order.fix_quantities()

    assert changed == {"BX-06": (4, 6)}
    assert order.quantity_of("BX-06") == 6 and order.problems() == ()
    order.confirm()
    with pytest.raises(Exception):
        order.fix_quantities()
