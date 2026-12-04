from datetime import date

import pytest

from invoicing import (
    Ledger,
    ReportPeriod,
    add_business_days,
    add_months,
    month_period,
    quarter_period,
)
from ledger_helpers import ledger_with, make_invoice


def test_add_months_keeps_the_day():
    assert add_months(date(2026, 1, 15), 2) == date(2026, 3, 15)


def test_add_months_stops_at_the_end_of_a_shorter_month():
    assert add_months(date(2026, 1, 31), 1) == date(2026, 2, 28)
    assert add_months(date(2028, 1, 31), 1) == date(2028, 2, 29)


def test_add_months_goes_back_for_a_negative_count():
    assert add_months(date(2026, 3, 31), -1) == date(2026, 2, 28)
    assert add_months(date(2026, 1, 10), -2) == date(2025, 11, 10)


def test_add_months_crosses_years():
    assert add_months(date(2026, 11, 30), 3) == date(2027, 2, 28)


def test_add_business_days_skips_weekends():
    # 2026-03-06 is a Friday.
    assert add_business_days(date(2026, 3, 6), 1) == date(2026, 3, 9)
    assert add_business_days(date(2026, 3, 6), 5) == date(2026, 3, 13)


def test_add_business_days_from_a_weekend_starts_on_monday():
    # 2026-03-07 is a Saturday.
    assert add_business_days(date(2026, 3, 7), 1) == date(2026, 3, 9)


def test_add_zero_business_days_moves_a_weekend_day_to_monday():
    assert add_business_days(date(2026, 3, 8), 0) == date(2026, 3, 9)
    assert add_business_days(date(2026, 3, 4), 0) == date(2026, 3, 4)


def test_add_negative_business_days_goes_back():
    # 2026-03-09 is a Monday.
    assert add_business_days(date(2026, 3, 9), -1) == date(2026, 3, 6)


def test_month_period_covers_the_whole_month():
    period = month_period(2028, 2)

    assert (period.start, period.end) == (date(2028, 2, 1), date(2028, 2, 29))
    assert period.days == 29


@pytest.mark.parametrize(
    "quarter, start, end",
    [
        (1, date(2026, 1, 1), date(2026, 3, 31)),
        (2, date(2026, 4, 1), date(2026, 6, 30)),
        (3, date(2026, 7, 1), date(2026, 9, 30)),
        (4, date(2026, 10, 1), date(2026, 12, 31)),
    ],
)
def test_quarter_period_covers_three_months(quarter, start, end):
    period = quarter_period(2026, quarter)

    assert (period.start, period.end) == (start, end)


@pytest.mark.parametrize("quarter", [0, 5])
def test_quarter_period_needs_a_quarter_from_one_to_four(quarter):
    with pytest.raises(ValueError):
        quarter_period(2026, quarter)


def test_month_period_needs_a_real_month():
    with pytest.raises(ValueError):
        month_period(2026, 13)


def test_report_period_rejects_an_end_before_the_start():
    with pytest.raises(ValueError):
        ReportPeriod(date(2026, 3, 2), date(2026, 3, 1))


def test_report_period_contains_both_ends():
    period = ReportPeriod(date(2026, 3, 1), date(2026, 3, 31))

    assert period.contains(date(2026, 3, 1)) and period.contains(date(2026, 3, 31))
    assert not period.contains(date(2026, 4, 1))


def test_empty_ledger_starts_numbering_at_one():
    assert Ledger().next_invoice_number() == "INV-0001"


def test_next_invoice_number_follows_the_highest_number_of_the_prefix():
    ledger = ledger_with(make_invoice("INV-0007"), make_invoice("INV-0002"), make_invoice("OTHER-0100"))

    assert ledger.next_invoice_number() == "INV-0008"


def test_next_invoice_number_takes_another_prefix():
    ledger = ledger_with(make_invoice("INV-0007"), make_invoice("WEB-0041"))

    assert ledger.next_invoice_number("WEB-") == "WEB-0042"


def test_next_invoice_number_ignores_numbers_that_do_not_end_in_a_counter():
    assert ledger_with(make_invoice("INV-abc")).next_invoice_number() == "INV-0001"


def test_next_invoice_number_keeps_a_longer_counter_width():
    assert ledger_with(make_invoice("INV-00099")).next_invoice_number() == "INV-00100"
