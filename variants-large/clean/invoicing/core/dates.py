"""Dates: month arithmetic, day counts and report periods."""

import calendar
from dataclasses import dataclass
from collections.abc import Iterable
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


def is_leap_year(year: int) -> bool:
    """Return True if a year has 366 days."""
    return calendar.isleap(year)


def quarter_of(day: date) -> int:
    """Return the calendar quarter of a day, from 1 to 4."""
    return (day.month - 1) // 3 + 1


def quarter_label(day: date) -> str:
    """Return the quarter of a day as text, such as "2026-Q1"."""
    return f"{day.year}-Q{quarter_of(day)}"


def year_period(year: int) -> ReportPeriod:
    """Return the period of one calendar year."""
    return ReportPeriod(date(year, 1, 1), date(year, 12, 31))


def fiscal_year_period(year: int, first_month: int = 4) -> ReportPeriod:
    """Return the fiscal year that starts in a month of a year.

    The fiscal year 2026 that starts in April runs from 2026-04-01 to
    2027-03-31. With January as first month it is the calendar year.

    Raises:
        ValueError: If first_month is outside 1 to 12.
    """
    if not 1 <= first_month <= 12:
        raise ValueError(f"month must be 1 to 12, got {first_month}")
    start = date(year, first_month, 1)
    return ReportPeriod(start, previous_day(add_months(start, 12)))


def fiscal_year_of(day: date, first_month: int = 4) -> int:
    """Return the year in which the fiscal year of a day starts."""
    return day.year if day.month >= first_month else day.year - 1


def days_until(day: date, target: date) -> int:
    """Return the days from day until target, never below zero. A target in the past gives zero."""
    return max(days_between(day, target), 0)


def previous_business_day(day: date) -> date:
    """Return the closest business day before a day."""
    return add_business_days(day, -1)


def last_business_day_of_month(day: date) -> date:
    """Return the last Monday-to-Friday day of the month of a day."""
    last = month_end(day)
    while not is_business_day(last):
        last -= timedelta(days=1)
    return last


def days_of(period: ReportPeriod) -> tuple[date, ...]:
    """Return every day of a period in order, both ends included."""
    return tuple(period.start + timedelta(days=offset) for offset in range(period.days))


def business_days_in(period: ReportPeriod) -> int:
    """Return how many business days a period has, both ends included."""
    return sum(1 for day in days_of(period) if is_business_day(day))


def months_in(period: ReportPeriod) -> tuple[ReportPeriod, ...]:
    """Return the calendar months a period touches, each as a whole month, earliest first."""
    months = []
    day = month_start(period.start)
    while day <= period.end:
        months.append(month_period(day.year, day.month))
        day = add_months(day, 1)
    return tuple(months)


def easter_sunday(year: int) -> date:
    """Return Easter Sunday of a year in the Gregorian calendar.

    It uses the algorithm of Meeus, Jones and Butcher, which is valid for every year from 1583.
    """
    a = year % 19
    b, c = divmod(year, 100)
    d, e = divmod(b, 4)
    f = (b + 8) // 25
    g = (b - f + 1) // 3
    h = (19 * a + b - d - g + 15) % 30
    i, k = divmod(c, 4)
    l = (32 + 2 * e + 2 * i - h - k) % 7
    m = (a + 11 * h + 22 * l) // 451
    month, day_of_month = divmod(h + l - 7 * m + 114, 31)
    return date(year, month, day_of_month + 1)


# Public holidays on a fixed day, as (month, day), by country.
FIXED_HOLIDAYS = {
    "DE": ((1, 1), (5, 1), (10, 3), (12, 25), (12, 26)),
    "FR": ((1, 1), (5, 1), (5, 8), (7, 14), (8, 15), (11, 1), (11, 11), (12, 25)),
    "GB": ((1, 1), (12, 25), (12, 26)),
    "NL": ((1, 1), (4, 27), (12, 25), (12, 26)),
    "US": ((1, 1), (7, 4), (11, 11), (12, 25)),
}

# Public holidays that move with Easter, as days after Easter Sunday, by country.
EASTER_HOLIDAYS = {
    "DE": (-2, 1, 39, 50),
    "FR": (1, 39, 50),
    "GB": (-2, 1),
    "NL": (-2, 1, 39, 50),
    "US": (),
}


def holidays_of(year: int, country: str) -> frozenset[date]:
    """Return the public holidays of a country in a year, for the countries the library knows.

    The sets are national holidays only. Regional holidays are not included.
    An unknown country has none.
    """
    code = country.strip().upper()
    fixed = {date(year, month, day) for month, day in FIXED_HOLIDAYS.get(code, ())}
    easter = easter_sunday(year)
    moving = {easter + timedelta(days=offset) for offset in EASTER_HOLIDAYS.get(code, ())}
    return frozenset(fixed | moving)


class HolidayCalendar:
    """Business days of one country: Monday to Friday except its public holidays.

    extra_holidays adds days off of the business, such as a company outing.
    """

    def __init__(self, country: str, extra_holidays: Iterable[date] = ()) -> None:
        self._country = country.strip().upper()
        self._extra = frozenset(extra_holidays)

    @property
    def country(self) -> str:
        return self._country

    def is_holiday(self, day: date) -> bool:
        """Return True if the day is a public holiday of the country or an extra day off."""
        return day in self._extra or day in holidays_of(day.year, self._country)

    def is_business_day(self, day: date) -> bool:
        """Return True for a weekday that is not a holiday."""
        return is_business_day(day) and not self.is_holiday(day)

    def add_business_days(self, day: date, count: int) -> date:
        """Return the business day a number of business days after day, or before it for a negative count.

        With a count of zero, a day that is not a business day moves on to the next one.
        """
        if count == 0:
            while not self.is_business_day(day):
                day += timedelta(days=1)
            return day
        step = 1 if count > 0 else -1
        remaining = abs(count)
        while remaining:
            day += timedelta(days=step)
            if self.is_business_day(day):
                remaining -= 1
        return day

    def business_days_in(self, period: ReportPeriod) -> int:
        """Return how many business days a period has, both ends included."""
        return sum(1 for day in days_of(period) if self.is_business_day(day))

    def next_business_day(self, day: date) -> date:
        """Return the day itself if it is a business day, else the next one."""
        return self.add_business_days(day, 0)
