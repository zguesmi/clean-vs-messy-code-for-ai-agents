from datetime import date
from decimal import Decimal

import pytest

from conftest import make_customer
from invoicing import (
    Invoice,
    Ledger,
    LineItem,
    Order,
    PaymentTerms,
    Plan,
    Reminder,
    Subscription,
    TaxCategory,
    account_summary,
    cash_report,
    reminders_due,
    total_fees,
    render_account_summary,
    render_cash_report,
    render_customer_revenue,
    render_dunning_run,
    render_installments,
    render_invoice,
    render_ledger_events,
    render_order,
    render_period_revenue,
    render_picking_list,
    render_reminder_letter,
    render_revenue_report,
    render_subscription_summary,
    render_tax_report,
    revenue_by_customer,
    revenue_by_quarter,
    revenue_report,
    subscription_summary,
    tax_report,
)
from ledger_helpers import ACME, BETA, ledger_with, make_invoice, make_payment

DAY = date(2026, 3, 2)
MARCH = (date(2026, 3, 1), date(2026, 3, 31))


def _invoice(**options):
    invoice = Invoice(make_customer(tax_exempt=True), issue_date=DAY, number="INV-1", **options)
    invoice.add(LineItem("Chair", Decimal("100.00"), 1, sku="CH-01"))
    return invoice


# Invoice and order


def test_invoice_text_has_no_condition_lines_without_terms_or_references():
    assert render_invoice(_invoice()).splitlines()[-1].startswith("Total")


def test_invoice_text_shows_the_purchase_order_terms_and_notes():
    invoice = _invoice(purchase_order="PO-9", terms=PaymentTerms(14), notes="Thank you for your order.")

    text = render_invoice(invoice)

    assert "Your order: PO-9" in text
    assert "Payment terms: 14 days net" in text
    assert text.splitlines()[-1] == "Thank you for your order."


def test_invoice_text_shows_the_early_payment_offer():
    invoice = _invoice(terms=PaymentTerms(30, Decimal("2"), 10))

    assert "2% discount if paid by 2026-03-12: 98.00" in render_invoice(invoice)


def test_order_text_shows_status_shipments_and_backorder():
    order = Order(make_customer(tax_exempt=True), order_date=DAY, number="ORD-1", purchase_order="PO-9")
    order.add(LineItem("Chair", Decimal("10.00"), 5, sku="CH-01"))
    order.confirm()
    order.ship("CH-01", 2, date(2026, 3, 4), tracking="1Z9")

    text = render_order(order)

    assert text.startswith("Order ORD-1\nDate: 2026-03-02\nStatus: partly shipped\nYour order: PO-9")
    assert "2026-03-04  CH-01      2  1Z9" in text
    assert "CH-01: 3 units" in text


def test_draft_order_text_has_no_shipping_sections():
    order = Order(make_customer(tax_exempt=True), order_date=DAY)
    order.add(LineItem("Chair", Decimal("10.00"), 1, sku="CH-01"))

    text = render_order(order)

    assert "Shipments" not in text and "backorder" not in text
    assert text.startswith("Order\n")


def test_installments_text_lists_each_payment_and_the_total():
    text = render_installments(_invoice(), 3)

    lines = text.splitlines()
    assert lines[0] == "Payment plan for invoice INV-1"
    assert any("2026-05-01" in line and "33.33" in line for line in lines)
    assert lines[-1].endswith("100.00")


def test_picking_list_text_sorts_by_sku_and_totals_the_units():
    text = render_picking_list({"PN-01": 5, "BK-01": 1})

    lines = text.splitlines()
    assert lines[0] == "Picking list"
    assert lines[4].startswith("BK-01") and lines[5].startswith("PN-01")
    assert lines[-1] == "Total: 6 units"


def test_empty_picking_list_says_so():
    assert "Nothing to pick" in render_picking_list({})


# Reminders


def test_reminder_letter_has_a_message_and_a_deadline_by_level():
    reminder = Reminder("INV-1", "C-1", 3, 40, Decimal("100.00"), Decimal("10.00"))

    text = render_reminder_letter(reminder, date(2026, 5, 11))

    assert text.startswith("Date: 2026-05-11")
    assert "Final notice for invoice INV-1" in text
    assert "collection agency" in text
    assert text.splitlines()[-1] == "Please pay 110.00 by 2026-05-18."


def test_first_reminder_letter_gives_fourteen_days():
    reminder = Reminder("INV-1", "C-1", 1, 3, Decimal("100.00"), Decimal("0.00"))

    assert render_reminder_letter(reminder, date(2026, 4, 5)).splitlines()[-1] == "Please pay 100.00 by 2026-04-19."


def test_dunning_run_lists_reminders_and_fees():
    ledger = ledger_with(make_invoice("INV-1", "100.00"), make_invoice("INV-2", "50.00", BETA))

    text = render_dunning_run(reminders_due(ledger, date(2026, 4, 20)), date(2026, 4, 20))

    assert text.splitlines()[0] == "Dunning run on 2026-04-20"
    assert "INV-1" in text and "INV-2" in text
    fees = total_fees(reminders_due(ledger, date(2026, 4, 20)))
    assert text.splitlines()[-1] == f"2 reminders, fees {fees}"


def test_dunning_run_without_reminders():
    assert render_dunning_run((), DAY).endswith("No reminders due")


# Reports


def test_revenue_text_has_a_row_per_category_and_a_total():
    text = render_revenue_report(revenue_report(ledger_with(make_invoice()), *MARCH))

    lines = text.splitlines()
    assert lines[0] == "Revenue from 2026-03-01 to 2026-03-31"
    assert lines[-1].split() == ["Total", "100.00", "0.00", "100.00"]


def test_period_revenue_text_totals_the_periods():
    ledger = ledger_with(make_invoice("INV-1", "100.00"), make_invoice("INV-2", "50.00", issue_date=date(2026, 5, 1)))

    text = render_period_revenue(revenue_by_quarter(ledger, 2026), "Revenue 2026")

    lines = text.splitlines()
    assert lines[0] == "Revenue 2026"
    assert any(line.startswith("2026-Q2") and "50.00" in line for line in lines)
    assert lines[-1].split() == ["Total", "150.00", "0.00", "150.00"]


def test_customer_revenue_text_shows_shares():
    ledger = ledger_with(make_invoice("INV-1", "75.00", ACME), make_invoice("INV-2", "25.00", BETA))

    text = render_customer_revenue(revenue_by_customer(ledger, *MARCH))

    assert "75.0%" in text and "25.0%" in text


def test_customer_revenue_text_without_revenue_has_no_share():
    assert "-" in render_customer_revenue(revenue_by_customer(ledger_with(make_invoice("INV-1", "0.00")), *MARCH)).splitlines()[-1]


def test_tax_text_shows_rates_totals_and_untaxed_sales():
    berlin = make_customer("C-9", "Berlin")
    invoice = Invoice(berlin, issue_date=DAY, number="INV-9")
    invoice.add(LineItem("Chair", Decimal("100.00"), 1))

    text = render_tax_report(tax_report(ledger_with(invoice, make_invoice("INV-2", "40.00")), *MARCH))

    assert any(line.split()[:3] == ["DE", "standard", "19%"] for line in text.splitlines())
    assert "Total" in text
    assert "Tax exempt sales: 40.00" in text


def test_cash_text_lists_methods_and_the_total():
    ledger = ledger_with(make_invoice())
    ledger.record_payment(make_payment("60.00", DAY))

    text = render_cash_report(cash_report(ledger, *MARCH))

    assert text.splitlines()[-1].split() == ["Total", "1", "60.00", "0.00", "60.00"]


def test_subscription_summary_text_shows_counts_and_plans():
    subs = [Subscription(make_customer(), Plan("PRO", "Pro", Decimal("30.00")), date(2026, 1, 1))]

    text = render_subscription_summary(subscription_summary(subs, DAY))

    assert "Subscriptions on 2026-03-02" in text
    assert "Monthly recurring revenue:" in text and "30.00" in text
    assert "PRO" in text


def test_account_summary_text():
    ledger = ledger_with(make_invoice())

    text = render_account_summary(account_summary(ledger, "C-1", date(2026, 5, 1)))

    assert text.splitlines()[0] == "Account C-1 on 2026-05-01"
    assert "Oldest open invoice: 60 days" in text
    assert "Last payment:        none" in text
    assert "Average days to pay: unknown" in text


def test_ledger_events_text_and_the_empty_case():
    ledger = ledger_with(make_invoice())

    assert "invoice" in render_ledger_events(ledger.events())
    assert render_ledger_events(Ledger().events()) == "No ledger events"
