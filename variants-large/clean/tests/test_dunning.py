from datetime import date
from decimal import Decimal

import pytest

from conftest import DAY, make_customer
from invoicing import CustomerTier, Ledger, Reminder, reminders_due
from ledger_helpers import ACME, BETA, ledger_with, make_invoice, make_payment

# INV-1 is issued on 2026-03-02 for a standard customer, so it is due on 2026-04-01.
DUE = date(2026, 4, 1)


def _days_after_due(days: int) -> date:
    return date.fromordinal(DUE.toordinal() + days)


def test_no_reminders_for_an_empty_ledger():
    assert reminders_due(Ledger(), DUE) == ()


def test_no_reminder_before_the_due_date():
    assert reminders_due(ledger_with(make_invoice()), _days_after_due(-10)) == ()


def test_no_reminder_on_the_due_date():
    assert reminders_due(ledger_with(make_invoice()), DUE) == ()


def test_reminder_one_day_after_the_due_date():
    (reminder,) = reminders_due(ledger_with(make_invoice()), _days_after_due(1))

    assert reminder == Reminder("INV-1", "C-1", 1, 1, Decimal("100.00"), Decimal("0.00"))


@pytest.mark.parametrize(
    "days_after_due, level",
    [(1, 1), (14, 1), (15, 2), (29, 2), (30, 3), (90, 3)],
)
def test_reminder_level_follows_the_days_overdue(days_after_due, level):
    (reminder,) = reminders_due(ledger_with(make_invoice()), _days_after_due(days_after_due))

    assert reminder.level == level
    assert reminder.days_overdue == days_after_due


def test_first_reminder_is_free():
    (reminder,) = reminders_due(ledger_with(make_invoice()), _days_after_due(3))

    assert reminder.fee == Decimal("0.00")


def test_later_reminders_cost_more_than_earlier_ones():
    ledger = ledger_with(make_invoice())

    fees = [reminders_due(ledger, _days_after_due(days))[0].fee for days in (3, 20, 40)]

    assert fees[0] < fees[1] < fees[2]


def test_reminder_carries_the_open_amount_without_late_fee():
    ledger = ledger_with(make_invoice())
    ledger.record_payment(make_payment("40.00", _days_after_due(5)))

    (reminder,) = reminders_due(ledger, _days_after_due(40))

    assert reminder.open_amount == Decimal("60.00")


def test_paid_invoice_gets_no_reminder():
    ledger = ledger_with(make_invoice())
    ledger.record_payment(make_payment("100.00", _days_after_due(-5)))

    assert reminders_due(ledger, _days_after_due(20)) == ()


def test_payment_made_after_the_day_does_not_count():
    ledger = ledger_with(make_invoice())
    ledger.record_payment(make_payment("100.00", _days_after_due(10)))

    assert len(reminders_due(ledger, _days_after_due(5))) == 1
    assert reminders_due(ledger, _days_after_due(10)) == ()


def test_invoice_issued_after_the_day_gets_no_reminder():
    ledger = ledger_with(make_invoice(issue_date=date(2026, 6, 1)))

    assert reminders_due(ledger, date(2026, 5, 1)) == ()


def test_reminders_come_oldest_invoice_first():
    ledger = ledger_with(
        make_invoice("INV-2", issue_date=date(2026, 3, 20)),
        make_invoice("INV-1", issue_date=date(2026, 3, 2)),
    )

    reminders = reminders_due(ledger, date(2026, 5, 20))

    assert [reminder.invoice_number for reminder in reminders] == ["INV-1", "INV-2"]


def test_each_invoice_is_dunned_by_its_own_age():
    ledger = ledger_with(
        make_invoice("INV-1", issue_date=date(2026, 3, 2)),
        make_invoice("INV-2", issue_date=date(2026, 4, 10)),
    )

    first, second = reminders_due(ledger, date(2026, 5, 12))

    assert (first.invoice_number, first.level) == ("INV-1", 3)
    assert (second.invoice_number, second.level) == ("INV-2", 1)


def test_reminders_name_the_customer():
    ledger = ledger_with(make_invoice("INV-1"), make_invoice("INV-2", customer=BETA))

    reminders = reminders_due(ledger, _days_after_due(3))

    assert [reminder.customer_id for reminder in reminders] == ["C-1", "C-2"]


def test_due_date_follows_the_payment_terms_of_the_tier():
    silver = make_customer("C-5", "Silver Co", tier=CustomerTier.SILVER, tax_exempt=True)
    ledger = ledger_with(make_invoice("INV-5", customer=silver))

    # Silver customers have 45 days: due on 2026-04-16
    assert reminders_due(ledger, date(2026, 4, 16)) == ()
    assert len(reminders_due(ledger, date(2026, 4, 17))) == 1


def test_reminder_for_a_partly_paid_invoice_uses_the_open_amount():
    ledger = ledger_with(make_invoice("INV-1", "100.00"), make_invoice("INV-2", "200.00", customer=BETA))
    ledger.record_payment(make_payment("150.00", _days_after_due(2), customer=BETA))

    reminders = reminders_due(ledger, _days_after_due(3))

    assert [(r.invoice_number, r.open_amount) for r in reminders] == [
        ("INV-1", Decimal("100.00")),
        ("INV-2", Decimal("50.00")),
    ]


def test_acme_is_the_default_customer():
    assert ACME.customer_id == "C-1"
    assert DAY == date(2026, 3, 2)
