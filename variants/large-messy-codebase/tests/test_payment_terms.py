from datetime import date
from decimal import Decimal

import pytest

from conftest import make_customer
from invoicing import CustomerTier, Invoice, LateFeePolicy, LineItem, PaymentTerms

DAY = date(2026, 3, 12)


def _invoice(terms=None, customer=None, amount="200.00"):
    invoice = Invoice(customer or make_customer(tax_exempt=True), issue_date=DAY, number="INV-1", terms=terms)
    invoice.add(LineItem("Chair", Decimal(amount), 1))
    return invoice


def test_without_terms_the_tier_sets_the_due_date():
    assert _invoice().due_date == date(2026, 4, 11)


def test_terms_replace_the_terms_of_the_tier():
    gold = make_customer(tier=CustomerTier.GOLD, tax_exempt=True)

    invoice = _invoice(PaymentTerms(14), gold)

    assert invoice.due_date == date(2026, 3, 26)
    assert invoice.payment_terms_days == 14


def test_end_of_month_terms_count_from_the_end_of_the_issue_month():
    invoice = _invoice(PaymentTerms(30, end_of_month=True))

    assert invoice.due_date == date(2026, 4, 30)
    assert invoice.payment_terms_days == 49


def test_invoice_keeps_its_terms_and_references():
    terms = PaymentTerms(30)
    invoice = Invoice(issue_date=DAY, terms=terms, purchase_order=" PO-77 ", notes=" Thank you ")

    assert (invoice.terms, invoice.purchase_order, invoice.notes) == (terms, "PO-77", "Thank you")


def test_early_payment_discount_applies_up_to_the_last_day():
    invoice = _invoice(PaymentTerms(30, Decimal("2"), 10))

    assert invoice.early_payment_discount_on(date(2026, 3, 22)) == Decimal("4.00")
    assert invoice.early_payment_discount_on(date(2026, 3, 23)) == Decimal("0.00")


def test_amount_due_subtracts_the_early_payment_discount():
    invoice = _invoice(PaymentTerms(30, Decimal("2"), 10))

    assert invoice.amount_due_on(date(2026, 3, 20)) == Decimal("196.00")
    assert invoice.amount_due_on(date(2026, 4, 1)) == Decimal("200.00")


def test_amount_due_after_the_due_date_adds_the_late_fee_and_no_discount():
    invoice = _invoice(PaymentTerms(30, Decimal("2"), 10))

    assert invoice.amount_due_on(date(2026, 4, 20)) == Decimal("203.00")


def test_without_terms_there_is_no_discount():
    assert _invoice().early_payment_discount_on(DAY) == Decimal("0.00")


def test_terms_without_a_discount_give_none():
    assert _invoice(PaymentTerms(30)).early_payment_discount_on(DAY) == Decimal("0.00")


def test_discount_rounds_to_cents():
    invoice = _invoice(PaymentTerms(30, Decimal("1.5"), 10), amount="33.33")

    assert invoice.early_payment_discount_on(DAY) == Decimal("0.50")


@pytest.mark.parametrize(
    "arguments",
    [
        {"net_days": -1},
        {"net_days": 30, "discount_percent": Decimal("101"), "discount_days": 5},
        {"net_days": 30, "discount_percent": Decimal("-1"), "discount_days": 5},
        {"net_days": 30, "discount_percent": Decimal("2")},
        {"net_days": 30, "discount_percent": Decimal("2"), "discount_days": 31},
        {"net_days": 30, "discount_days": -1},
    ],
)
def test_bad_terms_are_rejected(arguments):
    with pytest.raises(ValueError):
        PaymentTerms(**arguments)


def test_terms_must_use_whole_days():
    with pytest.raises(ValueError):
        PaymentTerms(30.5)


def test_discount_deadline():
    assert PaymentTerms(30, Decimal("2"), 10).discount_deadline(DAY) == date(2026, 3, 22)
    assert PaymentTerms(30).discount_deadline(DAY) is None


def test_installments_split_the_total_and_add_up():
    invoice = _invoice(amount="100.00")

    plan = invoice.installments(3)

    assert [i.amount for i in plan] == [Decimal("33.34"), Decimal("33.33"), Decimal("33.33")]
    assert [i.number for i in plan] == [1, 2, 3]
    assert sum(i.amount for i in plan) == invoice.total


def test_installments_start_at_the_due_date_and_follow_monthly():
    plan = _invoice().installments(3)

    assert [i.due_date for i in plan] == [date(2026, 4, 11), date(2026, 5, 11), date(2026, 6, 11)]


def test_installments_may_start_on_another_day():
    plan = _invoice().installments(2, first_due=date(2026, 1, 31))

    assert [i.due_date for i in plan] == [date(2026, 1, 31), date(2026, 2, 28)]


def test_one_installment_is_the_whole_total():
    assert [i.amount for i in _invoice().installments(1)] == [Decimal("200.00")]


def test_installments_need_at_least_one_payment():
    with pytest.raises(ValueError):
        _invoice().installments(0)


def test_installments_include_tax():
    invoice = Invoice(make_customer(), issue_date=DAY)
    invoice.add(LineItem("Chair", Decimal("100.00"), 1))

    assert sum(i.amount for i in invoice.installments(4)) == Decimal("119.00")


def test_late_fee_policy_adds_a_grace_period():
    invoice = _invoice()
    policy = LateFeePolicy(grace_days=5)

    assert invoice.late_fee_on(date(2026, 4, 16), policy) == Decimal("0.00")
    assert invoice.late_fee_on(date(2026, 4, 17), policy) == Decimal("3.00")


def test_late_fee_policy_has_a_minimum_fee():
    invoice = _invoice(amount="10.00")

    assert invoice.late_fee_on(date(2026, 4, 12), LateFeePolicy(minimum_fee=Decimal("2.00"))) == Decimal("2.00")


def test_minimum_fee_is_not_charged_on_time():
    invoice = _invoice(amount="10.00")

    assert invoice.late_fee_on(date(2026, 4, 11), LateFeePolicy(minimum_fee=Decimal("2.00"))) == Decimal("0.00")


def test_late_fee_policy_caps_the_fee_at_a_share_of_the_total():
    invoice = _invoice()
    policy = LateFeePolicy(rate=Decimal("0.05"), cap_percent=Decimal("8"))

    assert invoice.late_fee_on(date(2026, 8, 1), policy) == Decimal("16.00")


def test_late_fee_policy_period_length():
    invoice = _invoice()

    assert invoice.late_fee_on(date(2026, 4, 25), LateFeePolicy(period_days=7)) == Decimal("6.00")


@pytest.mark.parametrize("arguments", [{"period_days": 0}, {"grace_days": -1}, {"rate": Decimal("-0.1")}])
def test_bad_late_fee_policies_are_rejected(arguments):
    with pytest.raises(ValueError):
        LateFeePolicy(**arguments)
