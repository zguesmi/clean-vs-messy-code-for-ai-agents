from datetime import date
from decimal import Decimal

from conftest import make_customer
from invoicing import (
    CreditReason,
    Invoice,
    LineItem,
    Order,
    Plan,
    Subscription,
    account_summary,
    aging_detail,
    credit_invoice,
    customer_statement,
    dunning_summary,
    invoice_statistics,
    mrr_movement,
    next_reminder,
    order_backlog,
    payment_behavior,
    render_aging_detail,
    reminders_due,
    render_credit_overview,
    render_credit_review,
    render_dunning_summary,
    render_invoice_statistics,
    render_mrr_movement,
    render_next_reminder,
    render_order_backlog,
    render_payment_behavior,
    render_renewal_forecast,
    render_statement_letter,
    render_statement_summary,
    render_tier_recommendations,
    render_vat_return,
    renewal_forecast,
    review_credit_limit,
    tier_recommendations,
    vat_return,
)
from ledger_helpers import ACME, ledger_with, make_invoice, make_payment

MARCH = (date(2026, 3, 1), date(2026, 3, 31))


def test_credit_overview_lists_notes_and_what_is_left():
    invoice = Invoice(make_customer(tax_exempt=True), issue_date=date(2026, 3, 2), number="INV-1")
    invoice.add(LineItem("Chair", Decimal("100.00"), 3, sku="CH-01"))
    credit_invoice(invoice, [LineItem("Chair", Decimal("100.00"), 1, sku="CH-01")], issue_date=date(2026, 3, 5), reason_code=CreditReason.DAMAGED)

    text = render_credit_overview(invoice)

    assert text.splitlines()[0] == "Credits of invoice INV-1"
    assert "CN-INV-1-01  2026-03-05  damaged  100.00" in text
    assert text.splitlines()[-1].split() == ["Left", "to", "credit:", "200.00"]


def test_credit_overview_without_notes():
    invoice = Invoice(issue_date=date(2026, 3, 2))

    assert "No credit notes" in render_credit_overview(invoice)
    assert render_credit_overview(invoice).startswith("Credits of invoice\n")


def test_credit_review_text():
    review = review_credit_limit(make_customer(), settled_invoices=0, average_days_to_pay=None, overdue_total=Decimal("0.00"))

    text = render_credit_review(review)

    assert "Action:          keep" in text and "Reason:          too little payment history" in text


def test_statement_letter_has_address_greeting_statement_and_closing():
    ledger = ledger_with(make_invoice())
    statement = customer_statement(ledger, "C-1", *MARCH)
    summary = account_summary(ledger, "C-1", date(2026, 5, 1))

    text = render_statement_letter(statement, ACME, summary)

    assert text.startswith("Acme Ltd    Statement date: 2026-03-31\nDE\n\nDear Acme Ltd,")
    assert "Statement C-1" in text
    assert "100.00 is past its due date" in text
    assert text.endswith("Thank you for your business.")


def test_statement_letter_without_overdue_amounts_only_thanks():
    statement = customer_statement(ledger_with(make_invoice()), "C-1", *MARCH)

    assert "past its due date" not in render_statement_letter(statement, ACME)


def test_statement_summary_shows_money_in_and_out():
    ledger = ledger_with(make_invoice("INV-1", "100.00"))
    ledger.record_payment(make_payment("30.00", date(2026, 3, 20)))

    text = render_statement_summary(customer_statement(ledger, "C-1", *MARCH))

    assert text.splitlines()[0] == "Statement C-1 from 2026-03-01 to 2026-03-31"
    assert "Invoiced:          100.00" in text
    assert "Paid and credited: 30.00" in text
    assert "Open invoices:     1" in text


def test_next_reminder_text():
    invoice = make_invoice("INV-1")

    assert render_next_reminder(next_reminder(invoice, date(2026, 4, 5))) == "Invoice INV-1 reaches level 2 (second reminder) on 2026-04-16, in 11 days"
    assert render_next_reminder(None) == "Invoice is at the last dunning level"


def test_dunning_summary_text_has_a_total_row():
    ledger = ledger_with(make_invoice("INV-1", "100.00"))

    text = render_dunning_summary(dunning_summary(ledger, date(2026, 4, 20)), date(2026, 4, 20))

    assert text.splitlines()[0] == "Dunning on 2026-04-20"
    (reminder,) = reminders_due(ledger, date(2026, 4, 20))
    assert text.splitlines()[-1].split() == ["Total", "1", "100.00", str(reminder.fee)]


def test_order_backlog_text():
    order = Order(make_customer(tax_exempt=True), order_date=date(2026, 3, 2))
    order.add(LineItem("Chair", Decimal("10.00"), 3, sku="CH-01"))

    text = render_order_backlog(order_backlog([order]))

    assert text.splitlines()[0] == "Order backlog"
    assert text.splitlines()[-1].split() == ["Total", "1", "3", "30.00"]


def test_payment_behavior_text():
    ledger = ledger_with(make_invoice("INV-1", "10.00", issue_date=date(2026, 3, 1)))
    ledger.record_payment(make_payment("10.00", date(2026, 3, 11)))

    assert "C-1  Acme Ltd        1      10.0    0%" in render_payment_behavior(payment_behavior(ledger))


def test_aging_detail_text():
    ledger = ledger_with(make_invoice("INV-1", "10.00"))

    text = render_aging_detail(aging_detail(ledger, date(2026, 4, 11)), date(2026, 4, 11))

    assert text.splitlines()[0] == "Open invoices on 2026-04-11"
    assert "INV-1" in text and "days_1_30" in text


def test_invoice_statistics_text():
    text = render_invoice_statistics(invoice_statistics(ledger_with(make_invoice("INV-1", "10.00")), *MARCH))

    assert "Invoices:  1" in text and "Largest:   10.00" in text


def test_vat_return_text():
    text = render_vat_return(vat_return(ledger_with(make_invoice()), *MARCH))

    assert text.splitlines()[0] == "Tax return DE from 2026-03-01 to 2026-03-31"
    assert "Tax exempt sales:     100.00" in text


def test_renewal_forecast_and_mrr_movement_text():
    subscriptions = [Subscription(make_customer(tax_exempt=True), Plan("A", "A", Decimal("30.00")), date(2026, 3, 10))]

    forecast = render_renewal_forecast(renewal_forecast(subscriptions, *MARCH))
    movement = render_mrr_movement(mrr_movement(subscriptions, *MARCH))

    assert forecast.splitlines()[-1].split() == ["Total", "1", "30.00"]
    assert "New:  +30.00" in movement and "Lost: 0.00" in movement


def test_tier_recommendations_text():
    text = render_tier_recommendations(tier_recommendations(ledger_with(make_invoice("INV-1", "6000.00")), date(2026, 6, 1)))

    assert "upgrade" in text and "silver" in text
