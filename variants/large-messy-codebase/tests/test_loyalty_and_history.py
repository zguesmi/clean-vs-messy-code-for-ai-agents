from datetime import date
from decimal import Decimal

import pytest

from conftest import make_customer
from invoicing import (
    Coupon,
    CreditNote,
    LineItem,
    LoyaltyBook,
    LoyaltyPolicy,
    Order,
    PaymentError,
    credit_exposure,
)
from ledger_helpers import ACME, BETA, ledger_with, make_invoice, make_payment

DAY = date(2026, 3, 2)


def test_points_are_earned_on_whole_currency_units():
    book = LoyaltyBook()

    assert book.earn("C-1", Decimal("123.99"), DAY) == 123
    assert book.earn("C-1", Decimal("0.99"), DAY) == 0
    assert book.earn("C-1", Decimal("-50.00"), DAY) == 0
    assert book.balance("C-1", DAY) == 123 and book.balance("C-2", DAY) == 0


def test_policy_rate_and_validation():
    book = LoyaltyBook(LoyaltyPolicy(points_per_currency_unit=Decimal("2")))

    assert book.earn("C-1", Decimal("10.00"), DAY) == 20
    for arguments in ({"points_per_currency_unit": Decimal("0")}, {"point_value": Decimal("-1")}, {"expiry_days": 0}):
        with pytest.raises(ValueError):
            LoyaltyPolicy(**arguments)


def test_points_expire_after_the_policy_days():
    book = LoyaltyBook(LoyaltyPolicy(expiry_days=100))
    book.earn("C-1", Decimal("50.00"), date(2026, 1, 1))
    book.earn("C-1", Decimal("30.00"), date(2026, 3, 1))

    assert book.balance("C-1", date(2026, 4, 10)) == 80
    assert book.balance("C-1", date(2026, 4, 11)) == 30
    assert book.expiring("C-1", date(2026, 3, 20), within_days=30) == 50
    assert book.expiring("C-1", date(2026, 3, 20), within_days=5) == 0


def test_spending_uses_the_oldest_points_first_and_returns_their_value():
    book = LoyaltyBook(LoyaltyPolicy(expiry_days=100))
    book.earn("C-1", Decimal("50.00"), date(2026, 1, 1))
    book.earn("C-1", Decimal("30.00"), date(2026, 3, 1))

    value = book.spend("C-1", 40, date(2026, 3, 5))

    assert value == Decimal("0.40")
    assert book.balance("C-1", date(2026, 3, 5)) == 40
    assert book.balance("C-1", date(2026, 4, 11)) == 30
    assert [entry.points for entry in book.history("C-1")] == [50, 30, -40]


def test_spending_more_than_the_balance_is_an_error():
    book = LoyaltyBook()
    book.earn("C-1", Decimal("10.00"), DAY)

    with pytest.raises(ValueError, match="has 10 points"):
        book.spend("C-1", 11, DAY)
    with pytest.raises(ValueError):
        book.spend("C-1", 0, DAY)


def test_spent_points_turn_into_a_coupon():
    book = LoyaltyBook()
    book.earn("C-1", Decimal("500.00"), DAY)

    coupon = Coupon("POINTS-C-1", amount_off=book.spend("C-1", 250, DAY))

    assert coupon.discount_for(Decimal("100.00")) == Decimal("2.50")


def test_ledger_as_of_replays_the_documents_of_a_day():
    ledger = ledger_with(make_invoice("INV-1", "100.00"), make_invoice("INV-2", "50.00", issue_date=date(2026, 4, 5)))
    ledger.record_payment(make_payment("100.00", date(2026, 3, 20)))
    ledger.record_credit_note(CreditNote(ACME, "CN-1", [LineItem("Chair", Decimal("10.00"), 1)], invoice_number="INV-2", issue_date=date(2026, 4, 9)))

    earlier = ledger.as_of(date(2026, 3, 31))

    assert [i.number for i in earlier.invoices()] == ["INV-1"]
    assert earlier.open_amount("INV-1") == Decimal("0.00")
    assert earlier.credit_notes() == ()
    assert ledger.as_of(date(2026, 4, 30)).open_amount("INV-2") == Decimal("40.00")
    assert len(ledger.invoices()) == 2


def test_merged_ledgers_hold_the_documents_of_both():
    first = ledger_with(make_invoice("INV-1", "100.00", ACME))
    second = ledger_with(make_invoice("OLD-1", "70.00", BETA, issue_date=date(2026, 1, 5)))
    second.record_payment(make_payment("70.00", date(2026, 1, 20), BETA))

    merged = first.merged_with(second)

    assert [i.number for i in merged.invoices()] == ["OLD-1", "INV-1"]
    assert merged.open_amount("OLD-1") == Decimal("0.00") and merged.balance("C-1") == Decimal("100.00")


def test_ledgers_with_the_same_invoice_number_do_not_merge():
    with pytest.raises(PaymentError, match="INV-1"):
        ledger_with(make_invoice("INV-1")).merged_with(ledger_with(make_invoice("INV-1", "5.00")))


def test_credit_exposure_adds_open_invoices_and_unbilled_orders():
    ledger = ledger_with(make_invoice("INV-1", "300.00"))
    order = Order(ACME, order_date=DAY)
    order.add(LineItem("Chair", Decimal("100.00"), 4, sku="CH-01"))
    order.confirm()
    order.ship("CH-01", 1, DAY)
    order.invoice_shipped(DAY)
    other = Order(BETA, order_date=DAY)
    other.add(LineItem("Desk", Decimal("900.00"), 1, sku="DK-01"))

    check = credit_exposure(ledger, ACME, DAY, [order, other])

    assert (check.outstanding, check.limit, check.exposure, check.status) == (Decimal("600.00"), Decimal("1000.00"), Decimal("600.00"), "ok")


def test_credit_exposure_of_an_unknown_customer_is_only_their_orders():
    order = Order(make_customer("C-9", "New", tax_exempt=True), order_date=DAY)
    order.add(LineItem("Desk", Decimal("850.00"), 1, sku="DK-01"))

    assert credit_exposure(ledger_with(), order.customer, DAY, [order]).status == "warning"
