from datetime import date, timedelta
from decimal import Decimal

import pytest

from invoicing import Ledger, aging_report
from ledger_helpers import ACME, BETA, ledger_with, make_invoice, make_payment

# INV-1 is issued on 2026-03-02 for a standard customer, so it is due on 2026-04-01.
DUE = date(2026, 4, 1)


def _after_due(days: int) -> date:
    return DUE + timedelta(days=days)


def test_empty_ledger_gives_no_rows_and_zero_totals():
    report = aging_report(Ledger(), DUE)

    assert report.rows == ()
    assert report.totals.total == Decimal("0.00")


def test_report_remembers_its_day():
    assert aging_report(Ledger(), DUE).on == DUE


def test_invoice_not_yet_due_is_current():
    (row,) = aging_report(ledger_with(make_invoice()), _after_due(-5)).rows

    assert row.current == Decimal("100.00")
    assert row.total == Decimal("100.00")


def test_invoice_on_its_due_date_is_current():
    (row,) = aging_report(ledger_with(make_invoice()), DUE).rows

    assert row.current == Decimal("100.00")


@pytest.mark.parametrize(
    "days, bucket",
    [
        (1, "days_1_30"),
        (30, "days_1_30"),
        (31, "days_31_60"),
        (60, "days_31_60"),
        (61, "days_61_90"),
        (90, "days_61_90"),
        (91, "over_90"),
        (400, "over_90"),
    ],
)
def test_overdue_invoice_lands_in_the_bucket_of_its_days_overdue(days, bucket):
    (row,) = aging_report(ledger_with(make_invoice()), _after_due(days)).rows

    assert getattr(row, bucket) == Decimal("100.00")
    assert row.total == Decimal("100.00")


def test_paid_invoice_is_not_in_the_report():
    ledger = ledger_with(make_invoice())
    ledger.record_payment(make_payment("100.00"))

    assert aging_report(ledger, _after_due(10)).rows == ()


def test_partly_paid_invoice_counts_its_open_amount():
    ledger = ledger_with(make_invoice())
    ledger.record_payment(make_payment("40.00"))

    (row,) = aging_report(ledger, _after_due(10)).rows

    assert row.days_1_30 == Decimal("60.00")


def test_payment_after_the_report_day_does_not_count():
    ledger = ledger_with(make_invoice())
    ledger.record_payment(make_payment("100.00", day=_after_due(20)))

    (row,) = aging_report(ledger, _after_due(10)).rows

    assert row.days_1_30 == Decimal("100.00")


def test_invoice_issued_after_the_report_day_is_left_out():
    ledger = ledger_with(make_invoice(issue_date=date(2026, 5, 1)))

    assert aging_report(ledger, DUE).rows == ()


def test_one_row_per_customer_sorted_by_customer_id():
    ledger = ledger_with(
        make_invoice("INV-2", "50.00", BETA),
        make_invoice("INV-1", "100.00", ACME),
        make_invoice("INV-3", "25.00", ACME),
    )

    report = aging_report(ledger, _after_due(5))

    assert [row.customer_id for row in report.rows] == ["C-1", "C-2"]
    assert report.rows[0].days_1_30 == Decimal("125.00")
    assert report.rows[1].days_1_30 == Decimal("50.00")


def test_row_carries_the_customer_name():
    (row,) = aging_report(ledger_with(make_invoice()), DUE).rows

    assert row.customer_name == "Acme Ltd"


def test_invoices_of_one_customer_spread_over_buckets():
    ledger = ledger_with(
        make_invoice("INV-1", "100.00", issue_date=date(2026, 3, 2)),
        make_invoice("INV-2", "30.00", issue_date=date(2026, 2, 1)),
    )

    (row,) = aging_report(ledger, date(2026, 4, 10)).rows

    assert row.days_1_30 == Decimal("100.00")
    assert row.days_31_60 == Decimal("30.00")
    assert row.total == Decimal("130.00")


def test_totals_add_up_the_rows():
    ledger = ledger_with(
        make_invoice("INV-1", "100.00", ACME),
        make_invoice("INV-2", "50.00", BETA, issue_date=date(2026, 2, 1)),
    )

    report = aging_report(ledger, _after_due(5))

    assert report.totals.days_1_30 == Decimal("100.00")
    assert report.totals.over_90 == Decimal("0.00")
    assert report.totals.days_31_60 == Decimal("50.00")
    assert report.totals.total == Decimal("150.00")


def test_credit_note_lowers_the_open_amount():
    from invoicing import CreditNote, LineItem

    ledger = ledger_with(make_invoice())
    note = CreditNote(ACME, "CN-1", [LineItem("Chair", Decimal("30.00"), 1)], invoice_number="INV-1", issue_date=date(2026, 3, 5))
    ledger.record_credit_note(note)

    (row,) = aging_report(ledger, DUE).rows

    assert row.current == Decimal("70.00")
