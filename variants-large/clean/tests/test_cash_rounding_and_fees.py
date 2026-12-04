from datetime import date
from decimal import Decimal

import pytest

from conftest import make_customer
from invoicing import (
    Invoice,
    LateFeePolicy,
    LineItem,
    render_coupon_usage,
    render_group_revenue,
    render_top_debtors,
    revenue_by_country,
    round_to_step,
    top_debtors,
)
from ledger_helpers import ledger_with, make_invoice


@pytest.mark.parametrize(
    "amount, step, rounded",
    [("10.02", "0.05", "10.00"), ("10.03", "0.05", "10.05"), ("10.025", "0.05", "10.05"), ("-10.03", "0.05", "-10.05"), ("12.34", "1", "12"), ("12.50", "1", "13"), ("12.34", "0.10", "12.30")],
)
def test_round_to_step_rounds_to_the_nearest_multiple_with_halves_away_from_zero(amount, step, rounded):
    assert round_to_step(Decimal(amount), Decimal(step)) == Decimal(rounded)


def test_round_to_step_keeps_the_decimals_of_the_step():
    assert str(round_to_step(Decimal("10.02"), Decimal("0.05"))) == "10.00"


@pytest.mark.parametrize("step", [Decimal("0"), Decimal("-0.05")])
def test_step_must_be_positive(step):
    with pytest.raises(ValueError):
        round_to_step(Decimal("1.00"), step)


def test_invoice_cash_total_and_rounding():
    invoice = Invoice(make_customer(), issue_date=date(2026, 3, 2))
    invoice.add(LineItem("Chair", Decimal("10.00"), 1))
    invoice.add(LineItem("Pen", Decimal("1.30"), 1))

    assert invoice.total == Decimal("13.45")
    assert (invoice.cash_total(), invoice.cash_rounding()) == (Decimal("13.45"), Decimal("0.00"))
    invoice.add(LineItem("Gum", Decimal("0.02"), 1))
    assert (invoice.total, invoice.cash_total(), invoice.cash_rounding()) == (Decimal("13.47"), Decimal("13.45"), Decimal("-0.02"))
    assert invoice.cash_total(Decimal("0.10")) == Decimal("13.50")


def test_late_fee_policy_description():
    assert LateFeePolicy().describe() == "1.5% of the total for every started period of 30 days"
    assert (
        LateFeePolicy(Decimal("0.02"), 14, 5, Decimal("2.00"), Decimal("8")).describe()
        == "2% of the total for every started period of 14 days, after 5 days of grace, at least 2.00, at most 8%"
    )


def test_days_until_the_cap():
    invoice = Invoice(make_customer(tax_exempt=True), issue_date=date(2026, 3, 2))
    invoice.add(LineItem("Chair", Decimal("200.00"), 1))

    assert invoice.days_until_late_fee_cap(LateFeePolicy(cap_percent=Decimal("6"))) == 91
    assert invoice.days_until_late_fee_cap(LateFeePolicy(cap_percent=Decimal("6"), grace_days=5)) == 96
    assert invoice.days_until_late_fee_cap(LateFeePolicy()) is None
    assert Invoice(issue_date=date(2026, 3, 2)).days_until_late_fee_cap(LateFeePolicy(cap_percent=Decimal("6"))) is None


def test_totals_shares():
    invoice = Invoice(make_customer(), issue_date=date(2026, 3, 2))
    invoice.add(LineItem("Chair", Decimal("100.00"), 1))

    assert (invoice.totals.discount_share, invoice.totals.tax_share, invoice.totals.is_empty) == (Decimal("0.0000"), Decimal("0.1597"), False)
    assert Invoice().totals.is_empty and Invoice().totals.tax_share == Decimal("0")


def test_group_revenue_and_debtor_texts():
    ledger = ledger_with(make_invoice("INV-1", "100.00"))
    march = (date(2026, 3, 1), date(2026, 3, 31))

    revenue = render_group_revenue(revenue_by_country(ledger, *march), "Revenue by country", "Country")
    debtors = render_top_debtors(top_debtors(ledger, date(2026, 4, 11)), date(2026, 4, 11))

    assert revenue.splitlines()[0] == "Revenue by country"
    assert revenue.splitlines()[-1].split() == ["Total", "1", "100.00", "0.00", "100.00"]
    assert debtors.splitlines()[0] == "Debtors on 2026-04-11"
    assert debtors.splitlines()[-1].split() == ["C-1", "Acme", "Ltd", "100.00", "100.00", "2026-04-01"]
    assert render_top_debtors((), date(2026, 4, 11)).endswith("Nobody owes anything")


def test_coupon_usage_text():
    text = render_coupon_usage([("A", 2, 5), ("B", 0, None)])

    assert [line.split() for line in text.splitlines()[-2:]] == [["A", "2", "5"], ["B", "0", "-"]]
    assert render_coupon_usage([]) == "No coupons"
