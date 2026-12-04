from datetime import date
from decimal import Decimal

import pytest

from conftest import make_customer
from invoicing import (
    CreditNote,
    CreditReason,
    LineItem,
    Payment,
    PaymentMethod,
    fees_charged,
    render_account_history,
    render_payment_receipt,
    reminder_history,
    send_reminders,
    upcoming_escalations,
)
from ledger_helpers import ACME, BETA, ledger_with, make_invoice, make_payment


def _note(customer=None):
    return CreditNote(
        customer or make_customer(), "CN-1", [LineItem("Chair", Decimal("100.00"), 2, sku="CH-01"), LineItem("Desk", Decimal("50.00"), 1)],
        invoice_number="INV-1", issue_date=date(2026, 3, 9), reason="Damaged", reason_code=CreditReason.DAMAGED,
    )


def test_credit_note_summary():
    summary = _note().summary()

    assert (summary.number, summary.lines, summary.units, summary.subtotal, summary.discounts, summary.tax, summary.total) == (
        "CN-1", 2, 3, Decimal("250.00"), Decimal("0.00"), Decimal("47.50"), Decimal("297.50"),
    )
    assert _note().unit_count == 3


def test_credit_note_share_of_an_invoice():
    note = _note(make_customer(tax_exempt=True))

    assert note.share_of(Decimal("500.00")) == Decimal("0.5000")
    assert note.share_of(Decimal("0.00")) is None


def test_with_number_returns_a_copy_with_another_number():
    note = _note()

    renumbered = note.with_number("CN-77")

    assert (renumbered.number, note.number) == ("CN-77", "CN-1")
    assert renumbered.total == note.total and renumbered.reason_code is CreditReason.DAMAGED


def test_credit_note_json_round_trip():
    note = _note()

    copy = CreditNote.from_json(note.to_json())

    assert (copy.number, copy.total, copy.reason_code, copy.invoice_number) == (note.number, note.total, note.reason_code, note.invoice_number)
    for text in ("", "[1]"):
        with pytest.raises(ValueError):
            CreditNote.from_json(text)


def test_upcoming_escalations_look_a_few_days_ahead():
    ledger = ledger_with(
        make_invoice("INV-1", "100.00"),
        make_invoice("INV-2", "50.00", BETA, issue_date=date(2026, 3, 10)),
        make_invoice("INV-3", "50.00", issue_date=date(2026, 3, 3)),
    )
    ledger.dispute("INV-3", date(2026, 4, 1), "Question")

    steps = upcoming_escalations(ledger, date(2026, 4, 12), days_ahead=5)

    assert [(s.invoice_number, s.level, s.starts_on, s.days_to_go) for s in steps] == [("INV-1", 2, date(2026, 4, 16), 4)]
    with pytest.raises(ValueError):
        upcoming_escalations(ledger, date(2026, 4, 12), days_ahead=-1)


def test_reminder_history_and_fees_charged_follow_the_reminders_sent():
    ledger = ledger_with(make_invoice("INV-1", "100.00"), make_invoice("INV-2", "100.00", BETA))
    send_reminders(ledger, date(2026, 4, 3))
    send_reminders(ledger, date(2026, 4, 20))
    send_reminders(ledger, date(2026, 5, 5))

    assert reminder_history(ledger, "INV-1") == (
        (1, date(2026, 4, 3), Decimal("0.00")),
        (2, date(2026, 4, 20), Decimal("5.00")),
        (3, date(2026, 5, 5), Decimal("10.00")),
    )
    assert fees_charged(ledger, "C-1") == Decimal("15.00")
    assert ledger.reminders_sent("INV-9") == ()


def test_receipt_lists_the_settled_invoices_and_credit_on_account():
    ledger = ledger_with(make_invoice("INV-1", "100.00"))
    payment = Payment("C-1", Decimal("130.00"), date(2026, 3, 20), reference="BANK-1", method=PaymentMethod.CARD)

    text = render_payment_receipt(payment, ledger.record_payment(payment))

    assert text.splitlines()[:5] == ["Receipt for payment of 130.00", "Received: 2026-03-20", "Customer: C-1", "Method: card", "Reference: BANK-1"]
    assert ["INV-1", "100.00"] in [line.split() for line in text.splitlines()]
    assert text.splitlines()[-1] == "On account: 30.00"


def test_receipt_without_open_invoices():
    text = render_payment_receipt(Payment("C-1", Decimal("10.00"), date(2026, 3, 20)), ())

    assert "No invoice was open" in text and text.splitlines()[-1] == "On account: 10.00"
    assert "Reference" not in text


def test_account_history_text():
    ledger = ledger_with(make_invoice("INV-1", "100.00"))
    ledger.record_payment(make_payment("40.00"))

    text = render_account_history(ledger.events("C-1"), "C-1")

    assert text.splitlines()[0] == "Account history of C-1"
    assert ["2026-03-20", "payment", "40.00"] == text.splitlines()[-1].split()
    assert render_account_history((), "C-9").endswith("Nothing recorded")
