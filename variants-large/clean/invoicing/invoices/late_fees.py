"""Late fees: what paying an invoice after its due date costs."""

import math
from dataclasses import dataclass
from datetime import date
from decimal import Decimal

from invoicing.core.dates import days_between
from invoicing.core.money import ZERO, percent_of, round_to_cents, to_non_negative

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
