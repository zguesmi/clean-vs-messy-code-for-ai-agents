"""Document numbers: a prefix plus a counter, such as INV-0001."""

from collections.abc import Iterable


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
