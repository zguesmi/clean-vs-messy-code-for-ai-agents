from decimal import ROUND_HALF_UP, Decimal

TWOPLACES = Decimal("0.01")
ZERO = Decimal("0.00")
HUNDRED = Decimal("100")


def rnd(x):
    return x.quantize(TWOPLACES, rounding=ROUND_HALF_UP)


def dec(val, name):
    # Floats are rejected because Decimal(0.1) is not 0.1.
    if isinstance(val, bool) or not isinstance(val, (Decimal, int)):
        raise TypeError(f"{name} must be a Decimal or int, got {type(val).__name__}")
    return Decimal(val)


def fmt(x):
    return f"{rnd(x):,.2f}"


def pct(r):
    return f"{(r * 100).normalize():f}%"


def to_cents(x):
    return int(rnd(x) * 100)


def from_cents(n):
    return Decimal(n) / 100


def parse_amount(s):
    s = s.replace(",", "").strip()
    return rnd(Decimal(s))


def check_positive(val, name):
    if val <= 0:
        raise ValueError(f"{name} must be positive")
    return val
