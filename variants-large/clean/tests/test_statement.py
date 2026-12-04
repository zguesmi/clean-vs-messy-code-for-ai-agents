from datetime import date
from decimal import Decimal

import pytest

from invoicing import CreditNote, Ledger, LineItem, PaymentError, customer_statement
from ledger_helpers import ACME, BETA, ledger_with, make_invoice, make_payment

START = date(2026, 3, 1)
END = date(2026, 3, 31)


def _credit(day=date(2026, 3, 9), amount="30.00", number="CN-1", invoice_number="INV-1"):
    return CreditNote(ACME, number, [LineItem("Chair", Decimal(amount), 1)], invoice_number=invoice_number, issue_date=day)


def test_unknown_customer_is_an_error():
    with pytest.raises(PaymentError):
        customer_statement(Ledger(), "C-9", START, END)


def test_period_must_not_end_before_it_starts():
    with pytest.raises(ValueError):
        customer_statement(ledger_with(make_invoice()), "C-1", END, START)


def test_statement_remembers_customer_and_period():
    statement = customer_statement(ledger_with(make_invoice()), "C-1", START, END)

    assert statement.customer_id == "C-1"
    assert (statement.start, statement.end) == (START, END)


def test_invoice_in_the_period_is_an_entry_and_moves_the_balance():
    statement = customer_statement(ledger_with(make_invoice()), "C-1", START, END)

    (entry,) = statement.entries
    assert (entry.kind, entry.reference, entry.amount, entry.balance) == ("invoice", "INV-1", Decimal("100.00"), Decimal("100.00"))
    assert entry.day == date(2026, 3, 2)
    assert statement.opening_balance == Decimal("0.00")
    assert statement.closing_balance == Decimal("100.00")


def test_documents_before_the_period_make_the_opening_balance():
    ledger = ledger_with(make_invoice(issue_date=date(2026, 2, 10)))

    statement = customer_statement(ledger, "C-1", START, END)

    assert statement.opening_balance == Decimal("100.00")
    assert statement.entries == ()
    assert statement.closing_balance == Decimal("100.00")


def test_payment_and_credit_note_lower_the_balance():
    ledger = ledger_with(make_invoice())
    ledger.record_credit_note(_credit())
    ledger.record_payment(make_payment("50.00", date(2026, 3, 20)))

    statement = customer_statement(ledger, "C-1", START, END)

    assert [(entry.kind, entry.amount, entry.balance) for entry in statement.entries] == [
        ("invoice", Decimal("100.00"), Decimal("100.00")),
        ("credit note", Decimal("-30.00"), Decimal("70.00")),
        ("payment", Decimal("-50.00"), Decimal("20.00")),
    ]
    assert statement.closing_balance == Decimal("20.00")


def test_entries_are_ordered_by_day():
    ledger = ledger_with(make_invoice("INV-2", "10.00", issue_date=date(2026, 3, 15)), make_invoice("INV-1", "20.00"))

    statement = customer_statement(ledger, "C-1", START, END)

    assert [entry.reference for entry in statement.entries] == ["INV-1", "INV-2"]


def test_same_day_entries_list_invoices_before_credit_notes_before_payments():
    day = date(2026, 3, 10)
    ledger = ledger_with(make_invoice("INV-1", "100.00", issue_date=day))
    ledger.record_payment(make_payment("10.00", day))
    ledger.record_credit_note(_credit(day))

    statement = customer_statement(ledger, "C-1", START, END)

    assert [entry.kind for entry in statement.entries] == ["invoice", "credit note", "payment"]


def test_closing_balance_is_opening_plus_entries():
    ledger = ledger_with(make_invoice("INV-0", "40.00", issue_date=date(2026, 1, 5)), make_invoice())
    ledger.record_payment(make_payment("25.00", date(2026, 3, 20)))

    statement = customer_statement(ledger, "C-1", START, END)

    assert statement.closing_balance == statement.opening_balance + sum(entry.amount for entry in statement.entries)


def test_documents_after_the_period_are_left_out():
    ledger = ledger_with(make_invoice(issue_date=date(2026, 4, 5)))
    ledger.record_payment(make_payment("10.00", date(2026, 4, 6)))

    statement = customer_statement(ledger, "C-1", START, END)

    assert statement.entries == ()
    assert statement.closing_balance == Decimal("0.00")


def test_other_customers_are_left_out():
    ledger = ledger_with(make_invoice("INV-1", "100.00", ACME), make_invoice("INV-2", "60.00", BETA))

    statement = customer_statement(ledger, "C-2", START, END)

    assert [entry.reference for entry in statement.entries] == ["INV-2"]


def test_open_items_list_invoices_with_money_to_pay_at_the_end():
    ledger = ledger_with(make_invoice("INV-1", "100.00"), make_invoice("INV-2", "60.00", issue_date=date(2026, 3, 10)))
    ledger.record_payment(make_payment("100.00", date(2026, 3, 20)))

    statement = customer_statement(ledger, "C-1", START, END)

    (item,) = statement.open_items
    assert (item.invoice_number, item.open_amount) == ("INV-2", Decimal("60.00"))
    assert item.due_date == date(2026, 4, 9)


def test_open_items_look_at_the_books_on_the_last_day():
    ledger = ledger_with(make_invoice())
    ledger.record_payment(make_payment("100.00", date(2026, 4, 5)))

    statement = customer_statement(ledger, "C-1", START, END)

    assert len(statement.open_items) == 1


def test_invoice_issued_after_the_period_is_not_an_open_item():
    ledger = ledger_with(make_invoice(), make_invoice("INV-2", issue_date=date(2026, 5, 1)))

    assert [item.invoice_number for item in customer_statement(ledger, "C-1", START, END).open_items] == ["INV-1"]
