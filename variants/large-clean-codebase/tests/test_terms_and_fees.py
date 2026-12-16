from datetime import date
from decimal import Decimal

import pytest

from conftest import make_customer
from invoicing import (
    Invoice,
    LateFeePolicy,
    LineItem,
    PAYMENT_TERMS_PRESETS,
    PaymentTerms,
    late_fee_schedule,
    late_interest,
)

DAY = date(2026, 3, 12)


@pytest.mark.parametrize(
    "text, terms",
    [
        ("net 30", PaymentTerms(30)),
        ("  NET   45 ", PaymentTerms(45)),
        ("2/10 net 30", PaymentTerms(30, Decimal("2"), 10)),
        ("1.5/10 Net 30", PaymentTerms(30, Decimal("1.5"), 10)),
        ("net 30 eom", PaymentTerms(30, end_of_month=True)),
        ("2/10 net 30 end of month", PaymentTerms(30, Decimal("2"), 10, True)),
    ],
)
def test_parse_reads_the_usual_forms(text, terms):
    assert PaymentTerms.parse(text) == terms


@pytest.mark.parametrize("text", ["", "30", "net", "net thirty", "2/10", "net 30 eom now", "-2/10 net 30"])
def test_parse_rejects_other_text(text):
    with pytest.raises(ValueError, match="not payment terms"):
        PaymentTerms.parse(text)


@pytest.mark.parametrize("text", ["net 30", "2/10 net 30", "net 30 end of month", "1.5/10 net 60 end of month"])
def test_describe_is_the_inverse_of_parse(text):
    assert PaymentTerms.parse(text).describe() == text


def test_presets_cover_the_common_terms():
    assert PAYMENT_TERMS_PRESETS["due on receipt"].due_date(DAY) == DAY
    assert PAYMENT_TERMS_PRESETS["2/10 net 30"].has_early_discount
    assert PAYMENT_TERMS_PRESETS["net 30 eom"].due_date(DAY) == date(2026, 4, 30)
    assert all(PaymentTerms.parse(name) == terms for name, terms in PAYMENT_TERMS_PRESETS.items() if name != "due on receipt")


def test_cost_of_skipping_the_discount_as_a_yearly_rate():
    assert PaymentTerms.parse("2/10 net 30").cost_of_skipping_discount() == Decimal("37.2")
    assert PaymentTerms.parse("net 30").cost_of_skipping_discount() is None
    assert PaymentTerms(10, Decimal("2"), 10).cost_of_skipping_discount() is None


def test_late_fee_schedule_lists_the_fee_from_each_period_on():
    due = date(2026, 4, 11)

    schedule = late_fee_schedule(Decimal("200.00"), due, 3)

    assert schedule == (
        (date(2026, 4, 12), Decimal("3.00")),
        (date(2026, 5, 12), Decimal("6.00")),
        (date(2026, 6, 11), Decimal("9.00")),
    )


def test_late_fee_schedule_follows_the_grace_days_and_cap():
    policy = LateFeePolicy(grace_days=5, cap_percent=Decimal("2"))

    schedule = late_fee_schedule(Decimal("200.00"), date(2026, 4, 11), 3, policy)

    assert [day for day, _ in schedule] == [date(2026, 4, 17), date(2026, 5, 17), date(2026, 6, 16)]
    assert [fee for _, fee in schedule] == [Decimal("3.00"), Decimal("4.00"), Decimal("4.00")]


def test_late_fee_schedule_needs_a_period():
    with pytest.raises(ValueError):
        late_fee_schedule(Decimal("1.00"), DAY, 0)


def test_late_interest_is_simple_interest_per_day():
    assert late_interest(Decimal("1000.00"), date(2026, 4, 1), date(2026, 5, 1), Decimal("0.08")) == Decimal("6.58")


def test_no_interest_on_time():
    assert late_interest(Decimal("1000.00"), date(2026, 4, 1), date(2026, 4, 1), Decimal("0.08")) == Decimal("0.00")


def test_invoice_status_follows_the_due_date():
    invoice = Invoice(make_customer(tax_exempt=True), issue_date=DAY)
    invoice.add(LineItem("Chair", Decimal("100.00"), 1))

    assert invoice.status_on(date(2026, 4, 10)) == "not due"
    assert invoice.status_on(date(2026, 4, 11)) == "due today"
    assert invoice.status_on(date(2026, 4, 12)) == "overdue"
    assert invoice.late_interest_on(date(2026, 4, 21), Decimal("0.0365")) == Decimal("0.10")


def test_copy_for_repeats_an_invoice():
    from invoicing import Coupon

    invoice = Invoice(make_customer("C-1", tax_exempt=True), issue_date=DAY, number="INV-1", terms=PaymentTerms(14), purchase_order="PO-1", notes="Hi")
    invoice.add(LineItem("Chair", Decimal("100.00"), 1))
    invoice.apply_coupon(Coupon("TEN", percent_off=Decimal("10"), expires_on=date(2026, 6, 30)))

    copy = invoice.copy_for(make_customer("C-2", tax_exempt=True), date(2026, 5, 1), "INV-2")

    assert (copy.number, copy.terms, copy.purchase_order, copy.notes) == ("INV-2", PaymentTerms(14), "PO-1", "Hi")
    assert copy.total == invoice.total
    assert copy.customer.customer_id == "C-2"
    assert invoice.copy_for(None, date(2026, 7, 1)).coupon is None
