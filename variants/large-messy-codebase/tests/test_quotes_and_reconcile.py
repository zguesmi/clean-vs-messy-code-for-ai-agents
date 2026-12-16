from datetime import date
from decimal import Decimal

import pytest

from conftest import make_customer
from invoicing import (
    Coupon,
    CreditLimitError,
    LineItem,
    OrderError,
    OrderStatus,
    Payment,
    Product,
    Quote,
    QuoteStatus,
)
from ledger_helpers import ACME, BETA, ledger_with, make_invoice

DAY = date(2026, 3, 2)
CUSTOMER = make_customer(tax_exempt=True)


def _quote(**options):
    quote = Quote(CUSTOMER, quote_date=DAY, number="Q-1", **options)
    quote.add(LineItem("Chair", Decimal("100.00"), 2, sku="CH-01"))
    return quote


def test_new_quote_is_a_draft_without_validity_dates():
    quote = _quote()

    assert quote.status is QuoteStatus.DRAFT
    assert (quote.sent_on, quote.valid_until, quote.valid_days) == (None, None, 30)
    assert quote.total == Decimal("200.00")


def test_sending_sets_the_last_valid_day():
    quote = _quote(valid_days=14)

    quote.send(date(2026, 3, 3))

    assert quote.status is QuoteStatus.SENT
    assert quote.valid_until == date(2026, 3, 16)


def test_sent_quote_cannot_change():
    quote = _quote()
    quote.send(DAY)

    with pytest.raises(OrderError):
        quote.add(LineItem("Desk", Decimal("1.00"), 1))
    with pytest.raises(OrderError):
        quote.apply_coupon(Coupon("TEN", percent_off=Decimal("10")))
    with pytest.raises(OrderError):
        quote.add_product(Product("PN-01", "Pen", Decimal("1.20")), 1)


def test_quote_needs_a_line_and_valid_days_before_it_is_sent():
    with pytest.raises(OrderError, match="at least one line"):
        Quote(CUSTOMER, quote_date=DAY).send(DAY)
    with pytest.raises(OrderError, match="at least one day"):
        Quote(CUSTOMER, quote_date=DAY, valid_days=0)


def test_accepting_makes_a_confirmed_order_with_the_lines_and_coupon():
    quote = _quote()
    quote.apply_coupon(Coupon("TEN", percent_off=Decimal("10")))
    quote.send(DAY)

    order = quote.accept(date(2026, 3, 31))

    assert quote.status is QuoteStatus.ACCEPTED
    assert order.status is OrderStatus.CONFIRMED
    assert (order.number, order.order_date, order.total) == ("Q-1", date(2026, 3, 31), Decimal("180.00"))
    assert order.line_items == quote.line_items


def test_accepting_after_the_last_day_expires_the_quote():
    quote = _quote(valid_days=10)
    quote.send(DAY)

    with pytest.raises(OrderError, match="expired on 2026-03-11"):
        quote.accept(date(2026, 3, 12))

    assert quote.status is QuoteStatus.EXPIRED


def test_accepting_on_the_last_valid_day_works():
    quote = _quote(valid_days=10)
    quote.send(DAY)

    quote.accept(date(2026, 3, 11))


def test_a_draft_quote_cannot_be_accepted_and_an_accepted_one_not_twice():
    quote = _quote()
    with pytest.raises(OrderError):
        quote.accept(DAY)
    quote.send(DAY)
    quote.accept(DAY)
    with pytest.raises(OrderError):
        quote.accept(DAY)


def test_accepting_checks_the_credit_limit():
    quote = Quote(CUSTOMER, quote_date=DAY)
    quote.add(LineItem("Desk", Decimal("1500.00"), 1, sku="DK-01"))
    quote.send(DAY)

    with pytest.raises(CreditLimitError):
        quote.accept(DAY)
    assert quote.status is QuoteStatus.SENT


def test_declining_keeps_the_reason():
    quote = _quote()
    quote.send(DAY)

    quote.decline(" Too expensive ")

    assert (quote.status, quote.decline_reason) == (QuoteStatus.DECLINED, "Too expensive")
    with pytest.raises(OrderError):
        quote.decline()


def test_expire_if_late():
    quote = _quote(valid_days=5)
    quote.send(DAY)

    assert not quote.expire_if_late(date(2026, 3, 6))
    assert quote.expire_if_late(date(2026, 3, 7))
    assert quote.status is QuoteStatus.EXPIRED
    assert not quote.expire_if_late(date(2026, 3, 30))


# Reconciliation


def _payment(amount, customer_id="C-1", reference="", invoice_number=""):
    return Payment(customer_id, Decimal(amount), date(2026, 3, 20), reference=reference, invoice_number=invoice_number)


def test_payments_match_by_invoice_number_reference_or_exact_amount():
    ledger = ledger_with(make_invoice("INV-1", "100.00"), make_invoice("INV-2", "250.00"), make_invoice("INV-3", "75.00", BETA))

    result = ledger.reconcile(
        [
            _payment("10.00", invoice_number="INV-1"),
            _payment("30.00", reference="Rechnung INV-2 danke"),
            _payment("75.00", customer_id="C-2"),
            _payment("11.11"),
        ]
    )

    assert [(m.payment.amount, m.invoice_number, m.reason) for m in result.matched] == [
        (Decimal("10.00"), "INV-1", "invoice number"),
        (Decimal("30.00"), "INV-2", "invoice number"),
        (Decimal("75.00"), "INV-3", "amount"),
    ]
    assert [p.amount for p in result.unmatched] == [Decimal("11.11")]
    assert result.ambiguous == ()


def test_payment_with_the_amount_of_two_invoices_is_ambiguous():
    ledger = ledger_with(make_invoice("INV-1", "100.00"), make_invoice("INV-2", "100.00"))

    result = ledger.reconcile([_payment("100.00")])

    assert result.matched == () and len(result.ambiguous) == 1


def test_an_invoice_takes_only_one_payment():
    ledger = ledger_with(make_invoice("INV-1", "100.00"))

    result = ledger.reconcile([_payment("100.00"), _payment("100.00")])

    assert len(result.matched) == 1 and len(result.unmatched) == 1


def test_a_payment_of_another_customer_does_not_match_by_number():
    ledger = ledger_with(make_invoice("INV-1", "100.00"))

    result = ledger.reconcile([_payment("100.00", customer_id="C-9", invoice_number="INV-1")])

    assert result.matched == () and len(result.unmatched) == 1


def test_paid_invoices_are_not_candidates():
    ledger = ledger_with(make_invoice("INV-1", "100.00"))
    ledger.record_payment(_payment("100.00"))

    assert len(ledger.reconcile([_payment("100.00")]).unmatched) == 1
