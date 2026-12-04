from datetime import date
from decimal import Decimal

from conftest import make_customer
from invoicing import (
    DirectDebitMandate,
    LineItem,
    Payment,
    Quote,
    render_direct_debit_run,
    render_parcels,
    render_payment_plan,
    render_quote,
    render_reconciliation,
    split_into_parcels,
)
from ledger_helpers import ledger_with, make_invoice

IBAN = "DE89370400440532013000"


def test_quote_text_shows_status_and_last_valid_day():
    quote = Quote(make_customer(tax_exempt=True), quote_date=date(2026, 3, 2), number="Q-1", valid_days=10)
    quote.add(LineItem("Chair", Decimal("100.00"), 2, sku="CH-01"))

    draft = render_quote(quote)
    quote.send(date(2026, 3, 3))
    sent = render_quote(quote)

    assert draft.startswith("Quote Q-1\nDate: 2026-03-02\nStatus: draft\nBill to:")
    assert "Valid until" not in draft
    assert "Status: sent\nValid until: 2026-03-12" in sent
    assert sent.splitlines()[-1].split() == ["Total", "200.00"]


def test_parcels_text_lists_contents_and_weights():
    parcels = split_into_parcels({"A": 3}, {"A": 400}, 1000)

    text = render_parcels(parcels)

    assert text.splitlines()[0] == "Parcels"
    rows = [line.split() for line in text.splitlines()]
    assert ["1", "2", "x", "A", "800", "g"] in rows and ["2", "1", "x", "A", "400", "g"] in rows
    assert text.splitlines()[-1] == "2 parcels"
    assert "Nothing to pack" in render_parcels(())


def test_payment_plan_text_shows_progress_and_status():
    ledger = ledger_with(make_invoice("INV-1", "90.00"))
    ledger.agree_payment_plan("INV-1", 3, date(2026, 4, 10), date(2026, 3, 3))
    ledger.record_payment(Payment("C-1", Decimal("45.00"), date(2026, 4, 11)))

    text = render_payment_plan(ledger.payment_plan("INV-1"), "INV-1", date(2026, 5, 12))

    assert text.splitlines()[0] == "Payment plan of invoice INV-1"
    rows = [line.split() for line in text.splitlines()]
    assert ["1", "2026-04-10", "30.00", "30.00", "paid"] in rows
    assert ["2", "2026-05-10", "30.00", "15.00", "open"] in rows
    assert text.splitlines()[-1] == "Status on 2026-05-12: behind"
    assert render_payment_plan((), "INV-9", date(2026, 5, 12)) == "Invoice INV-9 has no payment plan"


def test_reconciliation_text_shows_matches_and_what_is_left():
    ledger = ledger_with(make_invoice("INV-1", "100.00"))
    result = ledger.reconcile([Payment("C-1", Decimal("100.00"), date(2026, 3, 20)), Payment("C-1", Decimal("5.00"), date(2026, 3, 20))])

    text = render_reconciliation(result)

    assert ["C-1", "100.00", "INV-1", "amount"] in [line.split() for line in text.splitlines()]
    assert text.splitlines()[-1] == "Unmatched: C-1 5.00"
    assert "No matches" in render_reconciliation(ledger.reconcile([]))


def test_direct_debit_text_lists_collections_and_the_total():
    ledger = ledger_with(make_invoice("INV-1", "100.00", issue_date=date(2026, 1, 1)))
    payments = ledger.direct_debit_run([DirectDebitMandate("C-1", IBAN, date(2026, 1, 1))], date(2026, 3, 1))

    text = render_direct_debit_run(payments, date(2026, 3, 1))

    assert text.splitlines()[0] == "Direct debit run on 2026-03-01"
    assert text.splitlines()[-1] == "1 collection, total 100.00"
    assert "Nothing collected" in render_direct_debit_run((), date(2026, 3, 1))
