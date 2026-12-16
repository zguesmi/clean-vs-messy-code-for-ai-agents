from datetime import date
from decimal import Decimal

import pytest

from conftest import make_customer
from invoicing import (
    LineItem,
    Order,
    PaymentError,
    Plan,
    Refund,
    Subscription,
    close_month,
    dashboard,
    invoice_number_gaps,
    ledger_findings,
    render_dashboard,
    render_findings,
    render_month_end,
)
from ledger_helpers import ACME, BETA, ledger_with, make_invoice, make_payment

ON = date(2026, 3, 31)


def test_invoice_number_gaps_list_the_missing_numbers_with_the_width_of_the_highest():
    ledger = ledger_with(make_invoice("INV-0001"), make_invoice("INV-0002"), make_invoice("INV-0005"), make_invoice("OTHER-0100"), make_invoice("INV-0007"))

    assert invoice_number_gaps(ledger) == ("INV-0003", "INV-0004", "INV-0006")


def test_no_gaps_without_invoices_or_in_a_full_sequence():
    assert invoice_number_gaps(ledger_with()) == ()
    assert invoice_number_gaps(ledger_with(make_invoice("INV-1"), make_invoice("INV-2"))) == ()
    assert invoice_number_gaps(ledger_with(make_invoice("X-1")), "INV-") == ()


def test_findings_list_gaps_overpayment_unapplied_credit_and_old_disputes():
    ledger = ledger_with(make_invoice("INV-1", "100.00"), make_invoice("INV-3", "50.00"), make_invoice("INV-4", "20.00", BETA))
    ledger.record_payment(make_payment("900.00", date(2026, 3, 20), BETA))
    ledger.dispute("INV-1", date(2026, 1, 5), "Damaged")

    findings = ledger_findings(ledger, ON)

    assert [(f.kind, f.reference) for f in findings] == [("number_gap", "INV-2"), ("unapplied_credit", "C-2"), ("old_dispute", "INV-1")]


def test_a_recent_dispute_and_small_credit_are_not_findings():
    ledger = ledger_with(make_invoice("INV-1", "100.00"))
    ledger.record_payment(make_payment("120.00", date(2026, 3, 20)))
    ledger.dispute("INV-1", date(2026, 3, 25), "Question")

    assert ledger_findings(ledger, ON) == ()
    assert [f.kind for f in ledger_findings(ledger, ON, credit_limit=Decimal("10.00"))] == ["unapplied_credit"]


def test_dashboard_collects_the_figures_of_the_month():
    ledger = ledger_with(make_invoice("INV-1", "100.00", issue_date=date(2026, 3, 2)), make_invoice("INV-2", "40.00", BETA, issue_date=date(2026, 1, 2)))
    ledger.record_payment(make_payment("30.00", date(2026, 3, 20)))
    subscription = Subscription(make_customer(tax_exempt=True), Plan("PRO", "Pro", Decimal("30.00")), date(2026, 1, 1))
    order = Order(make_customer(tax_exempt=True), order_date=date(2026, 3, 1))
    order.add(LineItem("Chair", Decimal("10.00"), 4, sku="CH-01"))
    order.confirm()

    figures = dashboard(ledger, ON, [subscription], [order])

    assert (figures.revenue_to_date, figures.cash_received_to_date, figures.open_total) == (Decimal("100.00"), Decimal("30.00"), Decimal("110.00"))
    assert (figures.monthly_recurring_revenue, figures.backlog_units, figures.reminders_due) == (Decimal("30.00"), 4, 1)
    assert figures.overdue_share == Decimal("0.3636")
    assert figures.net_revenue_to_date == Decimal("100.00")


def test_dashboard_of_an_empty_business():
    figures = dashboard(ledger_with(), ON)

    assert figures.overdue_share is None and figures.open_total == Decimal("0.00") and figures.backlog_units == 0
    assert "none open" in render_dashboard(figures)


def test_dashboard_text():
    ledger = ledger_with(make_invoice("INV-1", "100.00", issue_date=date(2026, 3, 2)))

    text = render_dashboard(dashboard(ledger, ON))

    assert text.splitlines()[0] == "Dashboard on 2026-03-31"
    assert "Revenue this month:" in text and "100.00" in text and "Overdue share:" in text


def test_close_month_makes_statements_sends_reminders_and_closes_the_books():
    ledger = ledger_with(make_invoice("INV-1", "100.00", issue_date=date(2026, 2, 1)), make_invoice("INV-2", "40.00", BETA, issue_date=date(2026, 3, 10)))
    ledger.record_payment(make_payment("40.00", date(2026, 3, 12), BETA))

    summary = close_month(ledger, 2026, 3)

    assert (summary.period.start, summary.period.end) == (date(2026, 3, 1), date(2026, 3, 31))
    assert [s.customer_id for s in summary.statements] == ["C-1", "C-2"]
    assert [(r.invoice_number, r.level) for r in summary.reminders] == [("INV-1", 2)]
    assert summary.revenue.invoiced == Decimal("40.00")
    assert summary.findings == ()
    assert ledger.closed_through == date(2026, 3, 31)
    assert ledger.last_reminder_level("INV-1") == 2
    with pytest.raises(PaymentError):
        ledger.record_payment(make_payment("1.00", date(2026, 3, 31)))


def test_closing_a_month_twice_fails():
    ledger = ledger_with(make_invoice())
    close_month(ledger, 2026, 4)

    with pytest.raises(PaymentError):
        close_month(ledger, 2026, 3)


def test_close_month_needs_a_real_month():
    with pytest.raises(ValueError):
        close_month(ledger_with(), 2026, 13)


def test_month_end_text_and_findings_text():
    ledger = ledger_with(make_invoice("INV-1", "100.00", issue_date=date(2026, 2, 1)), make_invoice("INV-3", "10.00", issue_date=date(2026, 3, 3)))

    text = render_month_end(close_month(ledger, 2026, 3))

    assert text.splitlines()[0] == "Month end 2026-03"
    assert "Statements:" in text and "Reminders sent:" in text
    assert "number_gap" in text and "INV-2" in text
    assert render_findings(()) == "No findings"
