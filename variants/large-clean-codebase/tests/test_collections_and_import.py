from datetime import date
from decimal import Decimal

import pytest

from invoicing import (
    PaymentMethod,
    account_summary,
    average_open_age,
    collection_effectiveness,
    collection_effectiveness_index,
    credit_utilization,
    days_sales_outstanding,
    dunning_summary,
    next_reminder,
    paid_fraction,
    parse_bank_statement,
    payment_status,
    reminder_channel,
    reminders_due,
    reminders_to_send,
    send_reminders,
    weighted_average_age,
)
from ledger_helpers import ACME, BETA, ledger_with, make_invoice, make_payment

DUE = date(2026, 4, 1)


# Dunning


def test_dunning_summary_has_one_entry_per_level():
    ledger = ledger_with(
        make_invoice("INV-1", "100.00"),
        make_invoice("INV-2", "50.00", BETA, issue_date=date(2026, 3, 10)),
        make_invoice("INV-3", "10.00", issue_date=date(2026, 2, 1)),
    )

    summary = dunning_summary(ledger, date(2026, 4, 20))

    assert [(s.level, s.reminders, s.open_amount) for s in summary] == [
        (1, 1, Decimal("50.00")),
        (2, 1, Decimal("100.00")),
        (3, 1, Decimal("10.00")),
    ]
    assert [s.fees for s in summary] == [reminder.fee for level in (1, 2, 3) for reminder in reminders_due(ledger, date(2026, 4, 20)) if reminder.level == level]


def test_dunning_summary_without_reminders_shows_zeros():
    assert [s.reminders for s in dunning_summary(ledger_with(), DUE)] == [0, 0, 0]


@pytest.mark.parametrize("level, channel", [(1, "email"), (2, "letter"), (3, "registered letter")])
def test_each_level_has_a_channel(level, channel):
    assert reminder_channel(level) == channel


def test_unknown_level_has_no_channel():
    with pytest.raises(ValueError):
        reminder_channel(4)


def test_next_reminder_is_the_next_level_after_the_current_one():
    invoice = make_invoice("INV-1")

    first = next_reminder(invoice, date(2026, 3, 20))
    second = next_reminder(invoice, date(2026, 4, 5))

    assert (first.level, first.starts_on, first.days_to_go) == (1, date(2026, 4, 2), 13)
    assert (second.level, second.starts_on, second.days_to_go) == (2, date(2026, 4, 16), 11)
    assert next_reminder(invoice, date(2026, 5, 5)) is None


def test_send_reminders_records_them_so_they_go_out_once():
    ledger = ledger_with(make_invoice("INV-1", "100.00"))

    first = send_reminders(ledger, date(2026, 4, 3))
    again = send_reminders(ledger, date(2026, 4, 3))
    later = send_reminders(ledger, date(2026, 4, 20))

    assert [r.level for r in first] == [1]
    assert again == ()
    assert [r.level for r in later] == [2]
    assert ledger.last_reminder_level("INV-1") == 2


def test_reminders_to_send_does_not_record_anything():
    ledger = ledger_with(make_invoice("INV-1", "100.00"))

    assert len(reminders_to_send(ledger, date(2026, 4, 3))) == 1
    assert len(reminders_to_send(ledger, date(2026, 4, 3))) == 1


# Balances


@pytest.mark.parametrize(
    "total, open_amount, status, fraction",
    [("100.00", "100.00", "unpaid", "0"), ("100.00", "40.00", "partly paid", "0.6"), ("100.00", "0.00", "paid", "1"), ("0.00", "0.00", "paid", "1")],
)
def test_payment_status_and_paid_fraction(total, open_amount, status, fraction):
    assert payment_status(Decimal(total), Decimal(open_amount)) == status
    assert paid_fraction(Decimal(total), Decimal(open_amount)) == Decimal(fraction)


def test_days_sales_outstanding():
    assert days_sales_outstanding(Decimal("500.00"), Decimal("3000.00"), 90) == Decimal("15.0")
    assert days_sales_outstanding(Decimal("500.00"), Decimal("0.00"), 90) is None


def test_weighted_average_age():
    assert weighted_average_age([(Decimal("100.00"), 10), (Decimal("300.00"), 50)]) == Decimal("40.0")
    assert weighted_average_age([]) is None
    assert weighted_average_age([(Decimal("0.00"), 10)]) is None


def test_collection_effectiveness():
    assert collection_effectiveness(Decimal("1000.00"), Decimal("2000.00"), Decimal("1200.00"), Decimal("900.00")) == Decimal("85.7")
    assert collection_effectiveness(Decimal("0.00"), Decimal("100.00"), Decimal("100.00"), Decimal("100.00")) is None


def test_credit_utilization():
    assert credit_utilization(Decimal("250.00"), Decimal("1000.00")) == Decimal("0.2500")
    assert credit_utilization(Decimal("250.00"), Decimal("0.00")) is None


def test_average_open_age_weights_by_amount():
    ledger = ledger_with(make_invoice("INV-1", "100.00", issue_date=date(2026, 3, 1)), make_invoice("INV-2", "300.00", issue_date=date(2026, 3, 21)))

    assert average_open_age(ledger, date(2026, 3, 31)) == Decimal("15.0")
    assert average_open_age(ledger_with(), date(2026, 3, 31)) is None


def test_collection_effectiveness_index_of_a_period():
    ledger = ledger_with(
        make_invoice("INV-0", "100.00", issue_date=date(2026, 2, 1)),
        make_invoice("INV-1", "200.00", issue_date=date(2026, 3, 5)),
    )
    ledger.record_payment(make_payment("100.00", date(2026, 3, 10)))

    index = collection_effectiveness_index(ledger, date(2026, 3, 1), date(2026, 3, 31))

    # Opening 100, billed 200, closing 200 of which 200 is not yet due: collected 100 of 100 collectible.
    assert index == Decimal("100.0")


def test_account_summary_shows_the_credit_utilization():
    ledger = ledger_with(make_invoice("INV-1", "250.00"))

    assert account_summary(ledger, "C-1", date(2026, 3, 10)).credit_utilization == Decimal("0.2500")


# Bank statement import


def test_bank_statement_lines_become_payments():
    text = """
# date;customer;amount;reference;invoice;method
2026-03-20;C-1;1,250.50;BANK-1;INV-1;card
2026-03-21; C-2 ;40.00
"""

    result = parse_bank_statement(text)

    assert result.errors == ()
    first, second = result.payments
    assert (first.received_on, first.customer_id, first.amount, first.reference, first.invoice_number, first.method) == (
        date(2026, 3, 20), "C-1", Decimal("1250.50"), "BANK-1", "INV-1", PaymentMethod.CARD,
    )
    assert (second.customer_id, second.reference, second.method) == ("C-2", "", PaymentMethod.BANK_TRANSFER)


def test_bad_bank_lines_are_reported_with_their_line_number():
    text = "2026-03-20;C-1;10.00\nnot a line\n2026-13-01;C-1;5.00\n2026-03-20;C-1;ten\n2026-03-20;C-1;5.00;R;I;crypto\n2026-03-20;C-1;-5.00\n"

    result = parse_bank_statement(text)

    assert len(result.payments) == 1
    assert [e.line for e in result.errors] == [2, 3, 4, 5, 6]
    assert "at least a date" in result.errors[0].message
    assert "crypto" in result.errors[3].message
    assert result.errors[0].text == "not a line"


def test_bank_statement_takes_another_separator():
    result = parse_bank_statement("2026-03-20,C-1,10.00", separator=",")

    assert len(result.payments) == 1


def test_imported_payments_can_be_recorded():
    ledger = ledger_with(make_invoice("INV-1", "100.00"))

    for payment in parse_bank_statement("2026-03-20;C-1;100.00;BANK-1;INV-1").payments:
        ledger.record_payment(payment)

    assert ledger.open_invoices() == ()
