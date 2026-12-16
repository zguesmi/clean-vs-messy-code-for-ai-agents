from datetime import date
from decimal import Decimal

import pytest

from conftest import make_customer
from invoicing import (
    AccountSummary,
    Catalog,
    CreditNote,
    CustomerTier,
    Customer,
    Address,
    Invoice,
    Ledger,
    LineItem,
    Order,
    OrderStatus,
    Payment,
    PaymentError,
    PaymentMethod,
    Plan,
    BillingPeriod,
    Subscription,
    account_summary,
    aging_detail,
    aging_report,
    cash_report,
    churn_rate,
    customers_at_risk,
    earned_revenue,
    deferred_revenue,
    growth_percent,
    monthly_recurring_revenue,
    order_backlog,
    overdue_share,
    overdue_total,
    report_to_csv,
    reverse_charge_report,
    revenue_by_customer,
    revenue_by_month,
    revenue_by_quarter,
    revenue_by_sku,
    subscription_summary,
    tax_payable,
    tax_report,
    tax_report_by_quarter,
    tier_recommendations,
    top_customers,
    trailing_revenue,
)
from ledger_helpers import ACME, BETA, ledger_with, make_invoice, make_payment

DAY = date(2026, 3, 2)


def _invoice(number, customer, amount, day, sku="CH-01", quantity=1):
    invoice = Invoice(customer, issue_date=day, number=number)
    invoice.add(LineItem("Chair", Decimal(amount), quantity, sku=sku))
    return invoice


# Revenue over time and by customer


def test_revenue_by_month_has_twelve_rows_with_labels():
    ledger = ledger_with(make_invoice("INV-1", "100.00", issue_date=date(2026, 3, 2)), make_invoice("INV-2", "40.00", issue_date=date(2026, 3, 30)))

    months = revenue_by_month(ledger, 2026)

    assert len(months) == 12
    assert months[2].label == "2026-03"
    assert months[2].invoiced == Decimal("140.00")
    assert months[0].invoiced == Decimal("0.00")
    assert (months[1].start, months[1].end) == (date(2026, 2, 1), date(2026, 2, 28))


def test_revenue_by_quarter_groups_three_months():
    ledger = ledger_with(make_invoice("INV-1", "100.00", issue_date=date(2026, 3, 31)), make_invoice("INV-2", "40.00", issue_date=date(2026, 4, 1)))

    quarters = revenue_by_quarter(ledger, 2026)

    assert [q.label for q in quarters] == ["2026-Q1", "2026-Q2", "2026-Q3", "2026-Q4"]
    assert [q.invoiced for q in quarters[:2]] == [Decimal("100.00"), Decimal("40.00")]


def test_period_revenue_net_takes_credits_off():
    ledger = ledger_with(make_invoice())
    ledger.record_credit_note(CreditNote(ACME, "CN-1", [LineItem("Chair", Decimal("30.00"), 1)], invoice_number="INV-1", issue_date=DAY))

    assert revenue_by_month(ledger, 2026)[2].net == Decimal("70.00")


@pytest.mark.parametrize(
    "current, previous, expected",
    [("120.00", "100.00", "20.00"), ("80.00", "100.00", "-20.00"), ("100.00", "100.00", "0.00"), ("50.00", "0.00", None)],
)
def test_growth_percent(current, previous, expected):
    assert growth_percent(Decimal(current), Decimal(previous)) == (None if expected is None else Decimal(expected))


def test_revenue_by_customer_sorts_by_net_revenue():
    ledger = ledger_with(make_invoice("INV-1", "50.00", ACME), make_invoice("INV-2", "90.00", BETA), make_invoice("INV-3", "50.00", BETA))
    ledger.record_credit_note(CreditNote(BETA, "CN-1", [LineItem("Chair", Decimal("10.00"), 1)], invoice_number="INV-2", issue_date=DAY))

    rows = revenue_by_customer(ledger, DAY, DAY)

    assert [(r.customer_id, r.net) for r in rows] == [("C-2", Decimal("130.00")), ("C-1", Decimal("50.00"))]
    assert rows[0].customer_name == "Beta GmbH"


def test_top_customers_cuts_the_list():
    ledger = ledger_with(make_invoice("INV-1", "50.00", ACME), make_invoice("INV-2", "90.00", BETA))

    assert [r.customer_id for r in top_customers(ledger, DAY, DAY, 1)] == ["C-2"]
    assert top_customers(ledger, DAY, DAY, 0) == ()


def test_revenue_by_sku_adds_quantities_and_subtracts_credits():
    ledger = ledger_with(_invoice("INV-1", ACME, "10.00", DAY, "CH-01", 3), _invoice("INV-2", ACME, "2.00", DAY, "PN-01", 5))
    ledger.record_credit_note(CreditNote(ACME, "CN-1", [LineItem("Chair", Decimal("10.00"), 1, sku="CH-01")], invoice_number="INV-1", issue_date=DAY))

    rows = revenue_by_sku(ledger, DAY, DAY)

    assert [(r.sku, r.quantity, r.line_total) for r in rows] == [("CH-01", 2, Decimal("20.00")), ("PN-01", 5, Decimal("10.00"))]


def test_trailing_revenue_covers_twelve_months_up_to_the_day():
    ledger = ledger_with(
        _invoice("INV-1", ACME, "100.00", date(2025, 12, 31)),
        _invoice("INV-2", ACME, "50.00", date(2026, 1, 1)),
        _invoice("INV-3", ACME, "25.00", date(2026, 12, 31)),
    )

    assert trailing_revenue(ledger, "C-1", date(2026, 12, 31)) == Decimal("75.00")
    assert trailing_revenue(ledger, "C-9", date(2026, 12, 31)) == Decimal("0.00")


def test_tier_recommendations_follow_the_spend():
    silver = make_customer("C-3", "Silver Co", tier=CustomerTier.GOLD, tax_exempt=True)
    ledger = ledger_with(_invoice("INV-1", ACME, "6000.00", DAY), _invoice("INV-2", BETA, "10.00", DAY), _invoice("INV-3", silver, "10.00", DAY))

    rows = tier_recommendations(ledger, date(2026, 6, 1))

    assert [(r.customer_id, r.recommended_tier, r.change) for r in rows] == [
        ("C-1", CustomerTier.SILVER, "upgrade"),
        ("C-2", CustomerTier.STANDARD, "keep"),
        ("C-3", CustomerTier.STANDARD, "downgrade"),
    ]


def test_cash_report_groups_payments_by_method_with_fees():
    ledger = ledger_with(make_invoice("INV-1", "500.00"))
    ledger.record_payment(Payment("C-1", Decimal("100.00"), DAY, method=PaymentMethod.CARD))
    ledger.record_payment(Payment("C-1", Decimal("50.00"), DAY, method=PaymentMethod.CARD))
    ledger.record_payment(Payment("C-1", Decimal("200.00"), DAY))
    ledger.record_payment(Payment("C-1", Decimal("10.00"), date(2026, 5, 1)))

    report = cash_report(ledger, date(2026, 3, 1), date(2026, 3, 31))

    assert [(r.method, r.payments, r.amount, r.fees) for r in report.rows] == [
        (PaymentMethod.BANK_TRANSFER, 1, Decimal("200.00"), Decimal("0.00")),
        (PaymentMethod.CARD, 2, Decimal("150.00"), Decimal("4.95")),
    ]
    assert (report.amount, report.fees, report.net) == (Decimal("350.00"), Decimal("4.95"), Decimal("345.05"))


def test_order_backlog_counts_unshipped_units_by_status():
    customer = make_customer(tax_exempt=True)
    shipping = Order(customer, order_date=DAY)
    shipping.add(LineItem("Chair", Decimal("10.00"), 5, sku="CH-01"))
    shipping.confirm()
    shipping.ship("CH-01", 2, DAY)
    draft = Order(customer, order_date=DAY)
    draft.add(LineItem("Desk", Decimal("100.00"), 1, sku="DK-01"))

    rows = order_backlog([shipping, draft])

    assert [(r.status, r.orders, r.unshipped_units, r.unshipped_value) for r in rows] == [
        (OrderStatus.DRAFT, 1, 1, Decimal("100.00")),
        (OrderStatus.PARTLY_SHIPPED, 1, 3, Decimal("30.00")),
    ]


# Collections


def test_aging_detail_lists_open_invoices_most_overdue_first():
    ledger = ledger_with(
        make_invoice("INV-2", "40.00", issue_date=date(2026, 3, 1)),
        make_invoice("INV-1", "60.00", issue_date=date(2026, 1, 1)),
        make_invoice("INV-3", "10.00", issue_date=date(2026, 4, 20)),
    )
    ledger.record_payment(make_payment("10.00", date(2026, 4, 25)))

    details = aging_detail(ledger, date(2026, 5, 1))

    assert [(d.invoice_number, d.days_overdue, d.open_amount, d.bucket.value) for d in details] == [
        ("INV-1", 90, Decimal("50.00"), "days_61_90"),
        ("INV-2", 31, Decimal("40.00"), "days_31_60"),
        ("INV-3", 0, Decimal("10.00"), "current"),
    ]


def test_overdue_total_and_share():
    ledger = ledger_with(make_invoice("INV-1", "75.00"), make_invoice("INV-2", "25.00", issue_date=date(2026, 4, 20)))

    report = aging_report(ledger, date(2026, 5, 1))

    assert overdue_total(report) == Decimal("75.00")
    assert overdue_share(report) == Decimal("0.7500")


def test_overdue_share_of_nothing_is_none():
    assert overdue_share(aging_report(Ledger(), DAY)) is None


def test_customers_at_risk_have_old_debt_above_the_limit():
    ledger = ledger_with(
        make_invoice("INV-1", "1500.00", ACME, issue_date=date(2026, 1, 1)),
        make_invoice("INV-2", "900.00", BETA, issue_date=date(2026, 1, 1)),
        make_invoice("INV-3", "5000.00", BETA, issue_date=date(2026, 4, 20)),
    )

    risky = customers_at_risk(aging_report(ledger, date(2026, 5, 1)))

    assert [row.customer_id for row in risky] == ["C-1"]
    assert customers_at_risk(aging_report(ledger, date(2026, 5, 1)), Decimal("500.00"))[0].customer_id == "C-1"


def test_account_summary_pulls_the_account_together():
    ledger = ledger_with(make_invoice("INV-1", "100.00", issue_date=date(2026, 1, 1)), make_invoice("INV-2", "40.00", issue_date=date(2026, 4, 20)))
    ledger.record_payment(make_payment("30.00", date(2026, 2, 1)))

    summary = account_summary(ledger, "C-1", date(2026, 5, 1))

    assert isinstance(summary, AccountSummary)
    assert (summary.balance, summary.open_total, summary.overdue_total) == (Decimal("110.00"), Decimal("110.00"), Decimal("70.00"))
    assert summary.oldest_open_days == 120
    assert summary.last_payment_on == date(2026, 2, 1)
    assert summary.average_days_to_pay is None


def test_account_summary_of_a_settled_customer():
    ledger = ledger_with(make_invoice("INV-1", "100.00"))
    ledger.record_payment(make_payment("100.00", date(2026, 3, 12)))

    summary = account_summary(ledger, "C-1", date(2026, 5, 1))

    assert (summary.open_total, summary.oldest_open_days, summary.average_days_to_pay) == (Decimal("0.00"), None, Decimal("10.0"))


def test_account_summary_of_an_unknown_customer_is_an_error():
    with pytest.raises(PaymentError):
        account_summary(Ledger(), "C-9", DAY)


# Tax


def test_reverse_charge_report_lists_net_sales_per_customer():
    paris = Customer("C-9", "Paris SA", Address("FR"), vat_id="FR12345678901")
    ledger = ledger_with(_invoice("INV-1", paris, "200.00", DAY), _invoice("INV-2", make_customer(), "50.00", DAY))
    ledger.record_credit_note(CreditNote(paris, "CN-1", [LineItem("Chair", Decimal("50.00"), 1)], invoice_number="INV-1", issue_date=DAY))

    rows = reverse_charge_report(ledger, date(2026, 3, 1), date(2026, 3, 31))

    assert [(r.customer_id, r.vat_id, r.net) for r in rows] == [("C-9", "FR12345678901", Decimal("150.00"))]


def test_tax_report_by_quarter_and_tax_payable():
    berlin = make_customer("C-9", "Berlin")
    ledger = ledger_with(_invoice("INV-1", berlin, "100.00", date(2026, 2, 1)), _invoice("INV-2", berlin, "100.00", date(2026, 8, 1)))

    quarters = tax_report_by_quarter(ledger, 2026)

    assert [tax_payable(q) for q in quarters] == [Decimal("19.00"), Decimal("0.00"), Decimal("19.00"), Decimal("0.00")]
    assert tax_payable(tax_report(ledger, date(2026, 1, 1), date(2026, 12, 31))) == Decimal("38.00")


# Subscriptions

START = date(2026, 1, 1)
MONTHLY = Plan("PRO", "Pro", Decimal("30.00"))
YEARLY = Plan("YR", "Yearly", Decimal("120.00"), BillingPeriod.YEARLY)


def _subs():
    return [
        Subscription(make_customer("C-1"), MONTHLY, START),
        Subscription(make_customer("C-2"), YEARLY, START),
        Subscription(make_customer("C-3"), MONTHLY, date(2026, 6, 1)),
    ]


def test_monthly_recurring_revenue_counts_active_subscriptions_from_their_start():
    assert monthly_recurring_revenue(_subs(), date(2026, 3, 1)) == Decimal("40.00")
    assert monthly_recurring_revenue(_subs(), date(2026, 6, 1)) == Decimal("70.00")


def test_paused_and_cancelled_subscriptions_have_no_recurring_revenue():
    subs = _subs()
    subs[0].pause(date(2026, 1, 10))
    subs[1].cancel(date(2026, 1, 10))

    assert monthly_recurring_revenue(subs, date(2026, 3, 1)) == Decimal("0.00")


def test_subscription_summary_counts_statuses_and_plans():
    subs = _subs()
    subs[0].pause(date(2026, 1, 10))
    subs.append(Subscription(make_customer("C-4"), MONTHLY, START))
    subs[3].cancel(date(2026, 2, 1))

    summary = subscription_summary(subs, date(2026, 3, 1))

    assert (summary.active, summary.paused, summary.cancelled) == (1, 1, 1)
    assert [(p.plan_code, p.subscriptions, p.monthly) for p in summary.plans] == [("YR", 1, Decimal("10.00"))]
    assert summary.annual_recurring_revenue == Decimal("120.00")


def test_earned_and_deferred_revenue_add_up_to_the_period_prices():
    subs = _subs()[:1]
    on = date(2026, 1, 11)

    assert Decimal("0.00") < earned_revenue(subs, on) < Decimal("30.00")
    assert earned_revenue(subs, on) + deferred_revenue(subs, on) == Decimal("30.00")


def test_churn_rate_is_the_share_of_running_subscriptions_that_ended():
    subs = _subs()
    subs[0].cancel(date(2026, 3, 10))

    assert churn_rate(subs, date(2026, 3, 1), date(2026, 3, 31)) == Decimal("0.5000")
    assert churn_rate(subs, date(2026, 4, 1), date(2026, 4, 30)) == Decimal("0.0000")


def test_churn_rate_without_running_subscriptions_is_none():
    assert churn_rate([], date(2026, 3, 1), date(2026, 3, 31)) is None


# CSV of the new reports


def test_tuple_reports_export_with_the_header_of_their_rows():
    ledger = ledger_with(make_invoice())

    text = report_to_csv(revenue_by_customer(ledger, DAY, DAY))

    assert text.splitlines() == ["customer_id,customer_name,invoiced,credited,net", "C-1,Acme Ltd,100.00,0.00,100.00"]


def test_an_empty_tuple_report_exports_as_empty_text():
    assert report_to_csv(()) == ""


def test_cash_report_exports_with_a_total_row():
    ledger = ledger_with(make_invoice())
    ledger.record_payment(make_payment("10.00", DAY))

    lines = report_to_csv(cash_report(ledger, DAY, DAY)).splitlines()

    assert lines == ["method,payments,amount,fees,net", "bank transfer,1,10.00,0.00,10.00", "TOTAL,1,10.00,0.00,10.00"]


def test_subscription_summary_exports_plans_and_total():
    lines = report_to_csv(subscription_summary(_subs(), date(2026, 3, 1))).splitlines()

    assert lines == ["plan,subscriptions,monthly", "PRO,1,30.00", "YR,1,10.00", "TOTAL,2,40.00"]


def test_a_tuple_of_unknown_rows_is_a_type_error():
    with pytest.raises(TypeError):
        report_to_csv((1, 2))
