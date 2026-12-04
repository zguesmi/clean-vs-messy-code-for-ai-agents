from datetime import date
from decimal import Decimal

from invoicing import (
    Ledger,
    Reminder,
    aging_report,
    customer_statement,
    reminders_due,
    render_aging_report,
    render_reminder,
    render_statement,
)
from ledger_helpers import BETA, ledger_with, make_invoice, make_payment

START = date(2026, 3, 1)
END = date(2026, 3, 31)


def test_statement_text_with_entries_and_open_items():
    ledger = ledger_with(make_invoice("INV-1", "100.00"))
    ledger.record_payment(make_payment("40.00", date(2026, 3, 20)))

    text = render_statement(customer_statement(ledger, "C-1", START, END))

    assert text == (
        "Statement C-1\n"
        "Period: 2026-03-01 to 2026-03-31\n"
        "\n"
        "Opening balance                         0.00\n"
        "2026-03-02 invoice      INV-1               100.00      100.00\n"
        "2026-03-20 payment                          -40.00       60.00\n"
        "Closing balance                        60.00\n"
        "\n"
        "Open invoices\n"
        "INV-1               due 2026-04-01         60.00"
    )


def test_statement_text_without_entries_or_open_items_has_no_open_section():
    ledger = ledger_with(make_invoice("INV-1", "100.00", issue_date=date(2026, 2, 1)))
    ledger.record_payment(make_payment("100.00", date(2026, 2, 20)))

    text = render_statement(customer_statement(ledger, "C-1", START, END))

    assert "Open invoices" not in text
    assert text.splitlines()[-1].startswith("Closing balance")


def test_statement_text_uses_thousands_separators():
    ledger = ledger_with(make_invoice("INV-2", "1234.50", BETA))

    assert "1,234.50" in render_statement(customer_statement(ledger, "C-2", START, END))


def test_reminder_text_shows_the_fee_and_the_amount_due_now():
    reminder = Reminder("INV-1", "C-1", 2, 24, Decimal("60.00"), Decimal("5.00"))

    assert render_reminder(reminder) == (
        "Second reminder for invoice INV-1\n"
        "Customer: C-1\n"
        "Days overdue: 24\n"
        "\n"
        "Open amount                            60.00\n"
        "Reminder fee                            5.00\n"
        "Amount due now                         65.00"
    )


def test_reminder_titles_follow_the_level():
    titles = {
        level: render_reminder(Reminder("INV-1", "C-1", level, 40, Decimal("10.00"), Decimal("0.00"))).splitlines()[0]
        for level in (1, 2, 3)
    }

    assert titles == {
        1: "Payment reminder for invoice INV-1",
        2: "Second reminder for invoice INV-1",
        3: "Final notice for invoice INV-1",
    }


def test_reminder_text_of_a_real_reminder():
    ledger = ledger_with(make_invoice("INV-1", "100.00"))
    (reminder,) = reminders_due(ledger, date(2026, 4, 3))

    assert "Amount due now                        100.00" in render_reminder(reminder)


def test_aging_text_has_a_row_per_customer_and_a_total():
    ledger = ledger_with(make_invoice("INV-1", "100.00"), make_invoice("INV-2", "1234.50", BETA))
    ledger.record_payment(make_payment("40.00", date(2026, 3, 20)))

    text = render_aging_report(aging_report(ledger, date(2026, 4, 25)))

    assert text == (
        "Aging report on 2026-04-25\n"
        "\n"
        "Customer            Current       1-30      31-60      61-90    Over 90      Total\n"
        "Acme Ltd               0.00      60.00       0.00       0.00       0.00      60.00\n"
        "Beta GmbH              0.00   1,234.50       0.00       0.00       0.00   1,234.50\n"
        "Total                  0.00   1,294.50       0.00       0.00       0.00   1,294.50"
    )


def test_aging_text_of_an_empty_ledger_has_the_header_and_a_total_row():
    lines = render_aging_report(aging_report(Ledger(), END)).splitlines()

    assert lines[0] == "Aging report on 2026-03-31"
    assert lines[-1].startswith("Total")
    assert len(lines) == 4
