"""Dates: month arithmetic, day counts and report periods."""

import calendar
from dataclasses import dataclass
from datetime import date, timedelta


def days_in_month(year: int, month: int) -> int:
    """Return the number of days of a calendar month."""
    return calendar.monthrange(year, month)[1]


def add_months(day: date, months: int) -> date:
    """Return the date a number of months after day, or before it when months is negative.

    When the target month is shorter, the result is the last day of that
    month: January 31 plus one month is February 28 (or 29 in a leap year).

    Args:
        day: The starting date.
        months: Whole months to add. May be negative.
    """
    month_index = day.year * 12 + (day.month - 1) + months
    year, month = divmod(month_index, 12)
    month += 1
    return date(year, month, min(day.day, days_in_month(year, month)))


def months_between(start: date, end: date) -> int:
    """Return the whole months from start to end. The result is negative when end is before start.

    A month is whole when its day is reached, or when end is the last day of a
    shorter month. January 31 to February 28 is one month, like add_months
    gives. January 15 to February 10 is none.
    """
    months = (end.year - start.year) * 12 + (end.month - start.month)
    if months > 0 and end.day < start.day and end != month_end(end):
        months -= 1
    if months < 0 and end.day > start.day:
        months += 1
    return months


def days_between(start: date, end: date) -> int:
    """Return the days from start to end. The result is negative when end is before start."""
    return (end - start).days


def month_start(day: date) -> date:
    """Return the first day of the month of day."""
    return day.replace(day=1)


def month_end(day: date) -> date:
    """Return the last day of the month of day."""
    return day.replace(day=days_in_month(day.year, day.month))


def previous_day(day: date) -> date:
    """Return the day before day."""
    return day - timedelta(days=1)


@dataclass(frozen=True)
class ReportPeriod:
    """A span of days that reports cover. Both ends are included."""

    start: date
    end: date

    def __post_init__(self) -> None:
        if self.end < self.start:
            raise ValueError(f"period ends on {self.end} before it starts on {self.start}")

    def contains(self, day: date) -> bool:
        """Return True if day lies in the period, ends included."""
        return self.start <= day <= self.end

    @property
    def days(self) -> int:
        """Number of days in the period, ends included."""
        return days_between(self.start, self.end) + 1

    @property
    def day_before(self) -> date:
        """The day before the period starts. Opening balances are taken on this day."""
        return previous_day(self.start)


def is_business_day(day: date) -> bool:
    """Return True for Monday to Friday. Holidays are not known."""
    return day.weekday() < 5


def add_business_days(day: date, count: int) -> date:
    """Return the day a number of business days after day, or before it when count is negative.

    Saturdays and Sundays do not count. With a count of zero a weekend day
    moves on to the next Monday and a business day stays.
    """
    if count == 0:
        while not is_business_day(day):
            day += timedelta(days=1)
        return day
    step = 1 if count > 0 else -1
    remaining = abs(count)
    while remaining:
        day += timedelta(days=step)
        if is_business_day(day):
            remaining -= 1
    return day


def month_period(year: int, month: int) -> ReportPeriod:
    """Return the period of one calendar month. Raise ValueError for a month outside 1 to 12."""
    if not 1 <= month <= 12:
        raise ValueError(f"month must be 1 to 12, got {month}")
    first = date(year, month, 1)
    return ReportPeriod(first, month_end(first))


def quarter_period(year: int, quarter: int) -> ReportPeriod:
    """Return the period of one calendar quarter. Raise ValueError for a quarter outside 1 to 4."""
    if not 1 <= quarter <= 4:
        raise ValueError(f"quarter must be 1 to 4, got {quarter}")
    first_month = 3 * (quarter - 1) + 1
    return ReportPeriod(date(year, first_month, 1), month_end(date(year, first_month + 2, 1)))


def months_of_year(year: int) -> tuple[ReportPeriod, ...]:
    """Return the twelve month periods of a year."""
    return tuple(month_period(year, month) for month in range(1, 13))


def quarters_of_year(year: int) -> tuple[ReportPeriod, ...]:
    """Return the four quarter periods of a year."""
    return tuple(quarter_period(year, quarter) for quarter in range(1, 5))
