import calendar
import re
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from datetime import date, timedelta
from decimal import Decimal, ROUND_HALF_UP














CENT = Decimal("0.01")


ZERO = Decimal("0.00")


HUNDRED = Decimal("100")


def rnd(amount: Decimal) -> Decimal:
    """Round to whole cents. Halves round away from zero, as on paper invoices.

    Args:
        amount: Any Decimal.

    Returns:
        The amount with exactly two decimals.
    """
    return amount.quantize(CENT, rounding=ROUND_HALF_UP)


def dec(value: object, field: str) -> Decimal:
    """Return value as a Decimal. Accept Decimal or int, reject anything else.

    Floats are rejected because Decimal(0.1) is not 0.1.

    Args:
        value: The amount to convert.
        field: The name of the field, used in the error message.

    Raises:
        TypeError: If value is a float, a bool, a string or any other type.
    """
    if isinstance(value, bool) or not isinstance(value, (Decimal, int)):
        raise TypeError(f"{field} must be a Decimal or int, got {type(value).__name__}")
    return Decimal(value)


def to_non_negative(value: object, field: str) -> Decimal:
    """Return value as a Decimal that is zero or more.

    Raises:
        TypeError: If value is not a Decimal or int.
        ValueError: If value is below zero.
    """
    amount = dec(value, field)
    if amount < 0:
        raise ValueError(f"{field} must not be negative")
    return amount


def to_positive(value: object, field: str) -> Decimal:
    """Return value as a Decimal that is above zero.

    Raises:
        TypeError: If value is not a Decimal or int.
        ValueError: If value is zero or below.
    """
    amount = dec(value, field)
    if amount <= 0:
        raise ValueError(f"{field} must be positive")
    return amount


def sum_amounts(amounts: Iterable[Decimal]) -> Decimal:
    """Add amounts. An empty sequence gives 0.00, not the int 0."""
    return sum(amounts, ZERO)


def fmt(amount: Decimal) -> str:
    """Format an amount with two decimals and thousands separators, for example 1,234.50."""
    return f"{rnd(amount):,.2f}"


def percent_of(amount: Decimal, percent: Decimal) -> Decimal:
    """Return a percentage of an amount, rounded to cents: 5 percent of 19.99 is 1.00."""
    return rnd(amount * percent / HUNDRED)


def percent_rate(part: Decimal, whole: Decimal) -> Decimal:
    """Return part as a percentage of whole, rounded to two decimals: 5 of 40 is 12.50.

    Raise ValueError if whole is not above zero.
    """
    if whole <= 0:
        raise ValueError("whole must be positive")
    return rnd(part * HUNDRED / whole)


def split_amount(amount: Decimal, parts: int) -> tuple[Decimal, ...]:
    """Split an amount into parts that differ by at most one cent and add up to the amount.

    The parts at the front get the leftover cents. Splitting 100.00 in three
    gives 33.34, 33.33 and 33.33.

    Raises:
        ValueError: If parts is below one or amount is negative.
    """
    if parts < 1:
        raise ValueError("parts must be at least 1")
    return allocate_amount(amount, [1] * parts)


def allocate_amount(amount: Decimal, weights: Sequence[Decimal | int]) -> tuple[Decimal, ...]:
    """Share an amount out in proportion to weights, in whole cents.

    Each share is rounded down to a cent first. The cents that are left go,
    one each, to the shares with the largest fraction of a cent lost. On a
    tie the earlier share wins. The shares always add up to the amount.

    Raises:
        ValueError: If amount is negative, a weight is negative, or the weights add up to zero.
    """
    if amount < 0:
        raise ValueError("amount must not be negative")
    if any(weight < 0 for weight in weights):
        raise ValueError("weights must not be negative")
    total_weight = sum(Decimal(weight) for weight in weights)
    if total_weight <= 0:
        raise ValueError("weights must add up to more than zero")
    cents = int(rnd(amount) / CENT)
    exact = [Decimal(cents) * Decimal(weight) / total_weight for weight in weights]
    shares = [int(value) for value in exact]
    by_lost_fraction = sorted(range(len(shares)), key=lambda index: (shares[index] - exact[index], index))
    for index in by_lost_fraction[: cents - sum(shares)]:
        shares[index] += 1
    return tuple(Decimal(share) * CENT for share in shares)


_PLAIN_NUMBER = re.compile(r"-?\d+(\.\d+)?")


_GROUPED_NUMBER = re.compile(r"-?\d{1,3}(,\d{3})+(\.\d+)?")


def parse_amount(text: str) -> Decimal:
    """Read an amount from text such as "12.50" or "1,234.50".

    Commas may only group thousands. A dot is the decimal mark.

    Raises:
        TypeError: If text is not a string.
        ValueError: If text is not a plain or grouped number.
    """
    if not isinstance(text, str):
        raise TypeError(f"amount must be text, got {type(text).__name__}")
    stripped = text.strip()
    if not (_PLAIN_NUMBER.fullmatch(stripped) or _GROUPED_NUMBER.fullmatch(stripped)):
        raise ValueError(f"not an amount: {text!r}")
    return Decimal(stripped.replace(",", ""))


def average_amount(amounts: Sequence[Decimal]) -> Decimal:
    """Return the average of amounts, rounded to cents. An empty sequence gives 0.00."""
    if not amounts:
        return ZERO
    return rnd(sum(amounts, ZERO) / len(amounts))


def median_amount(amounts: Sequence[Decimal]) -> Decimal:
    """Return the median of amounts, rounded to cents. With an even count it is the mean of the middle two.

    An empty sequence gives 0.00.
    """
    if not amounts:
        return ZERO
    ordered = sorted(amounts)
    middle = len(ordered) // 2
    if len(ordered) % 2:
        return rnd(ordered[middle])
    return rnd((ordered[middle - 1] + ordered[middle]) / 2)


# How each language writes 1234.50: the group separator and the decimal mark.
NUMBER_FORMATS = {
    "en": (",", "."),
    "de": (".", ","),
    "fr": ("\u202f", ","),
    "nl": (".", ","),
    "ch": ("\u2019", "."),
}


def format_amount_for(amount: Decimal, language: str) -> str:
    """Format an amount the way a language writes numbers: 1,234.50 in English and 1.234,50 in German.

    French uses a narrow no-break space between thousands. Swiss German uses an apostrophe.

    Raises:
        ValueError: If the language is not "en", "de", "fr", "nl" or "ch".
    """
    try:
        group, mark = NUMBER_FORMATS[language.strip().lower()]
    except KeyError:
        raise ValueError(f"unknown language {language!r}, expected one of {', '.join(NUMBER_FORMATS)}") from None
    return fmt(amount).replace(",", "\0").replace(".", mark).replace("\0", group)


def round_to_step(amount: Decimal, step: Decimal) -> Decimal:
    """Round an amount to the nearest multiple of a step, halves away from zero.

    Cash payments in some countries have no small coins: 0.05 is the step in
    Switzerland. The result has the number of decimals of the step.

    Raises:
        ValueError: If step is not above zero.
    """
    if step <= 0:
        raise ValueError("step must be positive")
    multiples = (amount / step).quantize(Decimal("1"), rounding=ROUND_HALF_UP)
    return (multiples * step).quantize(step, rounding=ROUND_HALF_UP) if step.as_tuple().exponent < 0 else multiples * step


# The symbol of each currency the library formats, and whether languages put it before or after the amount.
CURRENCY_SYMBOLS = {"EUR": "\u20ac", "USD": "$", "GBP": "\u00a3", "CHF": "CHF"}


_SYMBOL_BEFORE = {"en"}


def format_money(amount: Decimal, currency: str = "EUR", language: str = "en") -> str:
    """Format an amount with its currency the way a language writes it: "\u20ac1,234.50" in English and "1.234,50 \u20ac" in German.

    English puts the symbol in front. The other languages put it after the
    amount, with a space.

    Raises:
        ValueError: If the currency or the language is not known.
    """
    try:
        symbol = CURRENCY_SYMBOLS[currency.strip().upper()]
    except KeyError:
        raise ValueError(f"unknown currency {currency!r}, expected one of {', '.join(CURRENCY_SYMBOLS)}") from None
    number = format_amount_for(amount, language)
    if language.strip().lower() in _SYMBOL_BEFORE:
        return f"{symbol}{number}"
    return f"{number} {symbol}"


def pct(rate: Decimal) -> str:
    """Format a fraction as a percentage without trailing zeros: 0.19 is "19%" and 0.0725 is "7.25%"."""
    return f"{(rate * HUNDRED).normalize():f}%"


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


def format_number(prefix: str, sequence: int, width: int = 4) -> str:
    """Return the document number for a sequence value.

    Args:
        prefix: Text in front of the counter, for example "CN-".
        sequence: The counter value, one or more.
        width: Minimum digits of the counter. Shorter counters get leading zeros.

    Raises:
        ValueError: If sequence is below one.
    """
    if sequence < 1:
        raise ValueError("sequence must be at least 1")
    return f"{prefix}{sequence:0{width}d}"


class NumberSequence:
    """A counter that hands out document numbers in order.

    The first number is prefix plus 1. The sequence never repeats a number.
    """

    def __init__(self, prefix: str, *, width: int = 4, start: int = 1) -> None:
        if start < 1:
            raise ValueError("start must be at least 1")
        self._prefix = prefix
        self._width = width
        self._next = start

    def next_number(self) -> str:
        """Return the next number and move the counter on."""
        number = format_number(self._prefix, self._next, self._width)
        self._next += 1
        return number

    def peek(self) -> str:
        """Return the number next_number would give, without moving the counter on."""
        return format_number(self._prefix, self._next, self._width)

    def reserve(self, count: int) -> tuple[str, ...]:
        """Hand out several numbers at once, in order. Raise ValueError if count is below one."""
        if count < 1:
            raise ValueError("count must be at least 1")
        return tuple(self.next_number() for _ in range(count))

    def skip_to(self, sequence: int) -> None:
        """Move the counter on so that the next number has this sequence value.

        Raise ValueError if the sequence is below the counter. A number that was handed out is never given again.
        """
        if sequence < self._next:
            raise ValueError(f"sequence {sequence} was handed out already, the next is {self._next}")
        self._next = sequence

    @property
    def issued(self) -> int:
        """How many numbers this sequence has handed out, counting from its start."""
        return self._next - 1


def counter_of(number: str, prefix: str) -> int | None:
    """Return the counter of a document number, or None if it does not fit the prefix.

    "INV-0042" with the prefix "INV-" has the counter 42. A number with another
    prefix, or with text after the prefix, has none.
    """
    if not number.startswith(prefix):
        return None
    digits = number[len(prefix):]
    return int(digits) if digits.isascii() and digits.isdigit() else None


def next_number_after(prefix: str, existing: Iterable[str], width: int = 4) -> str:
    """Return the number that follows the highest existing number of a prefix.

    Numbers of other prefixes are ignored. The counter keeps the width of the
    highest existing counter when that is wider than width.
    """
    highest = 0
    highest_width = width
    for number in existing:
        counter = counter_of(number, prefix)
        if counter is not None and counter >= highest:
            highest = counter
            highest_width = max(width, len(number) - len(prefix))
    return format_number(prefix, highest + 1, highest_width)


class YearlySequence:
    """Document numbers that start again at one every year, such as INV-2026-0001.

    Some countries ask for numbers that restart each year. The counter of a
    year never goes back. Asking for a number in an earlier year than a year
    already used is allowed, so late documents can still be numbered, and
    each year has its own counter.
    """

    def __init__(self, prefix: str, *, width: int = 4) -> None:
        self._prefix = prefix
        self._width = width
        self._years: dict[int, NumberSequence] = {}

    def next_number(self, year: int) -> str:
        """Return the next number of a year, such as INV-2026-0003."""
        sequence = self._years.setdefault(year, NumberSequence(f"{self._prefix}{year}-", width=self._width))
        return sequence.next_number()

    def issued(self, year: int) -> int:
        """Return how many numbers a year has handed out."""
        return self._years[year].issued if year in self._years else 0

    def years(self) -> tuple[int, ...]:
        """Return the years that have handed out numbers, earliest first."""
        return tuple(sorted(self._years))


def to_cents(amount: Decimal) -> int:
    """Return an amount as a whole number of cents."""
    return int(rnd(amount) * 100)


def from_cents(cents: int) -> Decimal:
    """Return a whole number of cents as an amount with two decimals."""
    return Decimal(cents).scaleb(-2).quantize(CENT)


def check_positive(value: object, field: str) -> Decimal:
    """Return value as a Decimal that is above zero. Raise ValueError if it is not."""
    amount = dec(value, field)
    if amount <= 0:
        raise ValueError(f"{field} must be above zero")
    return amount
