from datetime import date
from decimal import Decimal

import pytest

from conftest import make_customer
from invoicing import (
    HolidayCalendar,
    NumberSequence,
    Order,
    ReportPeriod,
    easter_sunday,
    format_amount,
    format_amount_for,
    holidays_of,
)


@pytest.mark.parametrize(
    "year, easter",
    [(2024, date(2024, 3, 31)), (2025, date(2025, 4, 20)), (2026, date(2026, 4, 5)), (2038, date(2038, 4, 25)), (1999, date(1999, 4, 4))],
)
def test_easter_sunday(year, easter):
    assert easter_sunday(year) == easter


def test_german_holidays_of_2026():
    assert holidays_of(2026, "de") == {
        date(2026, 1, 1), date(2026, 4, 3), date(2026, 4, 6), date(2026, 5, 1), date(2026, 5, 14),
        date(2026, 5, 25), date(2026, 10, 3), date(2026, 12, 25), date(2026, 12, 26),
    }


def test_us_has_no_easter_holidays_and_unknown_countries_have_none():
    assert date(2026, 4, 3) not in holidays_of(2026, "US")
    assert date(2026, 7, 4) in holidays_of(2026, "US")
    assert holidays_of(2026, "JP") == frozenset()


def test_calendar_skips_holidays_and_weekends():
    calendar = HolidayCalendar("DE")

    # 2026-04-02 is a Thursday. Good Friday and Easter Monday are holidays.
    assert calendar.add_business_days(date(2026, 4, 2), 1) == date(2026, 4, 7)
    assert calendar.add_business_days(date(2026, 4, 7), -1) == date(2026, 4, 2)


def test_calendar_with_zero_days_moves_to_the_next_business_day():
    calendar = HolidayCalendar("DE")

    assert calendar.next_business_day(date(2026, 4, 3)) == date(2026, 4, 7)
    assert calendar.next_business_day(date(2026, 4, 8)) == date(2026, 4, 8)


def test_extra_days_off_count_as_holidays():
    calendar = HolidayCalendar("de", extra_holidays=[date(2026, 4, 8)])

    assert calendar.is_holiday(date(2026, 4, 8)) and calendar.is_holiday(date(2026, 5, 1))
    assert not calendar.is_business_day(date(2026, 4, 8))
    assert calendar.country == "DE"


def test_business_days_of_a_period_without_holidays():
    april = ReportPeriod(date(2026, 4, 1), date(2026, 4, 30))

    assert HolidayCalendar("DE").business_days_in(april) == 20
    assert HolidayCalendar("US").business_days_in(april) == 22


def test_promised_date_can_skip_holidays():
    order = Order(make_customer(), order_date=date(2026, 4, 2))

    assert order.promised_date(1) == date(2026, 4, 3)
    assert order.promised_date(1, HolidayCalendar("DE")) == date(2026, 4, 7)


@pytest.mark.parametrize(
    "language, text",
    [("en", "1,234,567.50"), ("de", "1.234.567,50"), ("fr", "1 234 567,50"), ("nl", "1.234.567,50"), ("ch", "1’234’567.50"), (" DE ", "1.234.567,50")],
)
def test_amounts_follow_the_number_format_of_a_language(language, text):
    assert format_amount_for(Decimal("1234567.5"), language) == text


def test_unknown_language_is_an_error():
    with pytest.raises(ValueError, match="unknown language"):
        format_amount_for(Decimal("1"), "xx")


def test_format_amount_is_the_english_format():
    assert format_amount(Decimal("1234.5")) == format_amount_for(Decimal("1234.5"), "en") == "1,234.50"


def test_number_sequence_peek_reserve_and_skip():
    sequence = NumberSequence("INV-", width=3)

    assert sequence.peek() == "INV-001"
    assert sequence.peek() == "INV-001"
    assert sequence.reserve(3) == ("INV-001", "INV-002", "INV-003")
    sequence.skip_to(10)
    assert sequence.next_number() == "INV-010"
    assert sequence.issued == 10


def test_number_sequence_never_repeats_a_number():
    sequence = NumberSequence("INV-")
    sequence.reserve(2)

    with pytest.raises(ValueError):
        sequence.skip_to(2)
    with pytest.raises(ValueError):
        sequence.reserve(0)
