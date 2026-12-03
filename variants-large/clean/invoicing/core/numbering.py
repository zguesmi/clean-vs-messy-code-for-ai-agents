"""Document numbers: a prefix plus a counter, such as INV-0001."""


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

    @property
    def issued(self) -> int:
        """How many numbers this sequence has handed out, counting from its start."""
        return self._next - 1
