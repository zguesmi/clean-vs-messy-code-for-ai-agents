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
