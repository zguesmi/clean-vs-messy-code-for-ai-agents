from datetime import date
from decimal import Decimal

import pytest

from conftest import make_customer
from invoicing import (
    BillingPeriod,
    CreditNote,
    Customer,
    Address,
    Invoice,
    Ledger,
    LineItem,
    Plan,
    ReportPeriod,
    Subscription,
    TaxCategory,
    average_amount,
    customer_concentration,
    invoice_statistics,
    median_amount,
    months_in,
    mrr_movement,
    payment_behavior,
    renewal_forecast,
    vat_return,
)
from ledger_helpers import ACME, BETA, ledger_with, make_invoice, make_payment

MARCH = (date(2026, 3, 1), date(2026, 3, 31))


def test_average_and_median_amounts():
    amounts = [Decimal("10.00"), Decimal("20.00"), Decimal("45.00"), Decimal("1.00")]

    assert average_amount(amounts) == Decimal("19.00")
    assert median_amount(amounts) == Decimal("15.00")
    assert median_amount(amounts[:3]) == Decimal("20.00")
    assert average_amount([]) == median_amount([]) == Decimal("0.00")
    assert average_amount([Decimal("1.00"), Decimal("2.00")]) == Decimal("1.50")


def test_months_in_lists_every_month_a_period_touches():
    months = months_in(ReportPeriod(date(2026, 1, 20), date(2026, 3, 5)))

    assert [(m.start, m.end) for m in months] == [
        (date(2026, 1, 1), date(2026, 1, 31)),
        (date(2026, 2, 1), date(2026, 2, 28)),
        (date(2026, 3, 1), date(2026, 3, 31)),
    ]


def test_invoice_statistics():
    ledger = ledger_with(make_invoice("INV-1", "10.00"), make_invoice("INV-2", "30.00"), make_invoice("INV-3", "20.00"), make_invoice("INV-4", "99.00", issue_date=date(2026, 5, 1)))

    stats = invoice_statistics(ledger, *MARCH)

    assert (stats.count, stats.total, stats.average, stats.median, stats.largest, stats.smallest) == (
        3, Decimal("60.00"), Decimal("20.00"), Decimal("20.00"), Decimal("30.00"), Decimal("10.00"),
    )


def test_invoice_statistics_of_an_empty_period():
    stats = invoice_statistics(Ledger(), *MARCH)

    assert stats.count == 0 and stats.total == stats.average == Decimal("0.00")


def test_customer_concentration_is_the_share_of_the_top_customers():
    ledger = ledger_with(make_invoice("INV-1", "60.00", ACME), make_invoice("INV-2", "40.00", BETA))

    assert customer_concentration(ledger, *MARCH, top=1) == Decimal("0.6000")
    assert customer_concentration(ledger, *MARCH, top=5) == Decimal("1.0000")
    assert customer_concentration(Ledger(), *MARCH) is None


def test_payment_behavior_ranks_the_slowest_payer_first():
    ledger = ledger_with(
        make_invoice("INV-1", "10.00", ACME, issue_date=date(2026, 3, 1)),
        make_invoice("INV-2", "10.00", ACME, issue_date=date(2026, 3, 1)),
        make_invoice("INV-3", "10.00", BETA, issue_date=date(2026, 3, 1)),
        make_invoice("INV-4", "10.00", BETA, issue_date=date(2026, 3, 1)),
    )
    ledger.record_payment(make_payment("10.00", date(2026, 3, 11)))
    ledger.record_payment(make_payment("10.00", date(2026, 3, 21)))
    ledger.record_payment(make_payment("10.00", date(2026, 5, 20), BETA))

    rows = payment_behavior(ledger)

    assert [(r.customer_id, r.settled, r.average_days, r.late) for r in rows] == [
        ("C-2", 1, Decimal("80.0"), 1),
        ("C-1", 2, Decimal("15.0"), 0),
    ]
    assert rows[0].late_share == Decimal("1.0000")


def test_vat_return_for_one_jurisdiction():
    berlin = make_customer("C-9", "Berlin")
    paris = Customer("C-8", "Paris SA", Address("FR"), vat_id="FR12345678901")
    invoices = []
    for number, customer, lines in [
        ("INV-1", berlin, [("A", "100.00", TaxCategory.STANDARD), ("B", "50.00", TaxCategory.REDUCED), ("C", "10.00", TaxCategory.ZERO)]),
        ("INV-2", paris, [("A", "200.00", TaxCategory.STANDARD)]),
        ("INV-3", ACME, [("A", "5.00", TaxCategory.STANDARD)]),
    ]:
        invoice = Invoice(customer, issue_date=date(2026, 3, 2), number=number)
        for description, price, category in lines:
            invoice.add(LineItem(description, Decimal(price), 1, category))
        invoices.append(invoice)

    result = vat_return(ledger_with(*invoices), *MARCH)

    assert result.jurisdiction == "DE"
    assert (result.standard_net, result.reduced_net, result.taxable_net) == (Decimal("100.00"), Decimal("50.00"), Decimal("150.00"))
    assert result.output_tax == Decimal("22.50")
    assert (result.zero_rated_net, result.exempt_net, result.reverse_charge_net) == (Decimal("10.00"), Decimal("5.00"), Decimal("200.00"))


def test_vat_return_takes_credit_notes_off():
    berlin = make_customer("C-9", "Berlin")
    invoice = Invoice(berlin, issue_date=date(2026, 3, 2), number="INV-1")
    invoice.add(LineItem("A", Decimal("100.00"), 1))
    ledger = ledger_with(invoice)
    ledger.record_credit_note(CreditNote(berlin, "CN-1", [LineItem("A", Decimal("50.00"), 1)], invoice_number="INV-1", issue_date=date(2026, 3, 9)))

    result = vat_return(ledger, *MARCH, jurisdiction="de")

    assert (result.standard_net, result.output_tax) == (Decimal("50.00"), Decimal("9.50"))


def test_renewal_forecast_sums_the_renewals_per_month():
    customer = make_customer(tax_exempt=True)
    subscriptions = [
        Subscription(customer, Plan("A", "A", Decimal("30.00")), date(2026, 1, 15)),
        Subscription(customer, Plan("B", "B", Decimal("10.00")), date(2026, 2, 1)),
    ]

    forecast = renewal_forecast(subscriptions, date(2026, 3, 1), date(2026, 5, 31))

    assert [(m.label, m.renewals, m.expected) for m in forecast] == [
        ("2026-03", 2, Decimal("40.00")),
        ("2026-04", 2, Decimal("40.00")),
        ("2026-05", 2, Decimal("40.00")),
    ]


def test_forecast_leaves_out_renewals_after_a_fixed_term_and_cancelled_subscriptions():
    customer = make_customer(tax_exempt=True)
    subscriptions = [
        Subscription(customer, Plan("A", "A", Decimal("30.00")), date(2026, 1, 15), term_periods=3),
        Subscription(customer, Plan("B", "B", Decimal("10.00")), date(2026, 1, 1)),
    ]
    subscriptions[1].cancel(date(2026, 1, 5))

    forecast = renewal_forecast(subscriptions, date(2026, 1, 1), date(2026, 5, 31))

    assert [m.renewals for m in forecast] == [1, 1, 1, 1, 1]


def test_mrr_movement_counts_new_and_lost_subscriptions():
    customer = make_customer(tax_exempt=True)
    new = Subscription(customer, Plan("A", "A", Decimal("30.00")), date(2026, 3, 10))
    old = Subscription(customer, Plan("B", "B", Decimal("120.00"), period=BillingPeriod.YEARLY), date(2025, 1, 1))
    old.cancel(date(2026, 3, 20))

    movement = mrr_movement([new, old], *MARCH)

    assert (movement.new, movement.lost, movement.net) == (Decimal("30.00"), Decimal("10.00"), Decimal("20.00"))
