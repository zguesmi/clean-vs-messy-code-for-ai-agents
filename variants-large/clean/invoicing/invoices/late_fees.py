"""Late fees: what paying an invoice after its due date costs."""

import math
from dataclasses import dataclass
from datetime import date, timedelta
from decimal import Decimal

from invoicing.core.dates import days_between
from invoicing.core.money import ZERO, format_percent, percent_of, round_to_cents, to_non_negative

# Late fee: this share of the invoice total for every started period overdue.
LATE_FEE_RATE = Decimal("0.015")
LATE_FEE_PERIOD_DAYS = 30


@dataclass(frozen=True)
class LateFeePolicy:
    """How late fees are charged.

    Each started period of period_days after the due date adds rate of the
    total. No fee is due during the first grace_days after the due date.
    Once a fee is due it is at least minimum_fee and at most cap_percent of
    the total. cap_percent None means no cap.
    """

    rate: Decimal = LATE_FEE_RATE
    period_days: int = LATE_FEE_PERIOD_DAYS
    grace_days: int = 0
    minimum_fee: Decimal = ZERO
    cap_percent: Decimal | None = None

    def __post_init__(self) -> None:
        object.__setattr__(self, "rate", to_non_negative(self.rate, "rate"))
        object.__setattr__(self, "minimum_fee", to_non_negative(self.minimum_fee, "minimum_fee"))
        if self.cap_percent is not None:
            object.__setattr__(self, "cap_percent", to_non_negative(self.cap_percent, "cap_percent"))
        if self.period_days < 1:
            raise ValueError("period_days must be at least 1")
        if self.grace_days < 0:
            raise ValueError("grace_days must not be negative")


    def describe(self) -> str:
        """Return the policy in words: "1.5% of the total for every started period of 30 days, after 5 days of grace, at least 2.00, at most 8%"."""
        text = f"{format_percent(self.rate)} of the total for every started period of {self.period_days} days"
        if self.grace_days:
            text += f", after {self.grace_days} days of grace"
        if self.minimum_fee:
            text += f", at least {self.minimum_fee}"
        if self.cap_percent is not None:
            text += f", at most {self.cap_percent.normalize():f}%"
        return text


DEFAULT_LATE_FEE_POLICY = LateFeePolicy()


def late_fee(total: Decimal, due: date, paid_on: date, policy: LateFeePolicy = DEFAULT_LATE_FEE_POLICY) -> Decimal:
    """Return the late fee on total when paid on paid_on, rounded to cents.

    Paying on the due date or earlier costs nothing. Each started period of
    the policy after the due date adds the rate of the policy to the fee.
    """
    days_late = days_between(due, paid_on)
    if days_late <= policy.grace_days:
        return ZERO
    started_periods = math.ceil(days_late / policy.period_days)
    fee = max(round_to_cents(total * policy.rate * started_periods), policy.minimum_fee)
    if policy.cap_percent is not None:
        fee = min(fee, percent_of(total, policy.cap_percent))
    return fee


def late_fee_schedule(total: Decimal, due: date, periods: int, policy: LateFeePolicy = DEFAULT_LATE_FEE_POLICY) -> tuple[tuple[date, Decimal], ...]:
    """Return the first day of each late period and the fee that is due from that day on.

    The first entry is the day after the grace days. The fee grows by the
    rate of the policy every period, up to the minimum and cap of the policy.

    Raises:
        ValueError: If periods is below one.
    """
    if periods < 1:
        raise ValueError("periods must be at least 1")
    first_day = due + timedelta(days=policy.grace_days + 1)
    return tuple(
        (first_day + timedelta(days=index * policy.period_days), late_fee(total, due, first_day + timedelta(days=index * policy.period_days), policy))
        for index in range(periods)
    )


def late_interest(total: Decimal, due: date, paid_on: date, annual_rate: Decimal) -> Decimal:
    """Return the interest on an overdue total: simple interest per day, rounded to cents.

    It is an alternative to the late fee, for customers whose contract says
    "statutory interest". Paying on or before the due date costs nothing.

    Args:
        total: The amount that was not paid on time.
        due: The due date.
        paid_on: The day the amount is paid.
        annual_rate: The yearly rate as a fraction: Decimal("0.08") is 8 percent.
    """
    days_late = days_between(due, paid_on)
    if days_late <= 0:
        return ZERO
    return round_to_cents(total * to_non_negative(annual_rate, "annual_rate") * days_late / DAYS_PER_YEAR)


DAYS_PER_YEAR = 365


def days_until_cap(total: Decimal, policy: LateFeePolicy) -> int | None:
    """Return the number of days after the due date at which the late fee reaches its cap, or None without a cap.

    The fee grows in whole periods, so the answer is the first day of the
    period in which the capped amount is reached, counted from the grace days.
    A cap that the first period reaches already gives the first day after the grace days.
    """
    if policy.cap_percent is None or policy.rate == 0 or total <= 0:
        return None
    limit = percent_of(total, policy.cap_percent)
    periods = 1
    while round_to_cents(total * policy.rate * periods) < limit and periods < 10000:
        periods += 1
    return policy.grace_days + (periods - 1) * policy.period_days + 1
