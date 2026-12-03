"""Coupons: promotion codes that take money off a document."""

from dataclasses import dataclass
from datetime import date
from decimal import Decimal

from invoicing.core.money import HUNDRED, ZERO, round_to_cents, to_non_negative, to_positive


@dataclass(frozen=True)
class Coupon:
    """A promotion code that takes money off a document.

    A coupon takes off either a percentage, percent_off, or a fixed amount,
    amount_off. percent_off is above 0 and at most 100. It gives nothing when
    the amount it applies to is below minimum_subtotal. It is valid up to and
    including expires_on, if set.
    """

    code: str
    percent_off: Decimal | None = None
    amount_off: Decimal | None = None
    minimum_subtotal: Decimal = ZERO
    expires_on: date | None = None

    def __post_init__(self) -> None:
        code = self.code.strip().upper()
        if not code:
            raise ValueError("code must not be empty")
        if (self.percent_off is None) == (self.amount_off is None):
            raise ValueError("a coupon needs exactly one of percent_off and amount_off")
        if self.percent_off is not None:
            percent_off = to_positive(self.percent_off, "percent_off")
            if percent_off > HUNDRED:
                raise ValueError("percent_off must be above 0 and at most 100")
            object.__setattr__(self, "percent_off", percent_off)
        if self.amount_off is not None:
            object.__setattr__(self, "amount_off", to_positive(self.amount_off, "amount_off"))
        object.__setattr__(self, "code", code)
        object.__setattr__(self, "minimum_subtotal", to_non_negative(self.minimum_subtotal, "minimum_subtotal"))

    def is_expired_on(self, day: date) -> bool:
        return self.expires_on is not None and day > self.expires_on

    def discount_for(self, amount: Decimal) -> Decimal:
        """Return how much the coupon takes off amount, rounded to cents.

        The discount is never more than amount itself.
        """
        if amount < self.minimum_subtotal:
            return ZERO
        if self.percent_off is not None:
            return round_to_cents(amount * self.percent_off / HUNDRED)
        return round_to_cents(min(self.amount_off, amount))
