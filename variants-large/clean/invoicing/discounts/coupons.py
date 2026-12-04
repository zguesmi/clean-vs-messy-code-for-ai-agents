"""Coupons: promotion codes that take money off a document."""

import re
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import date
from decimal import Decimal

from invoicing.core.errors import CouponError
from invoicing.core.money import HUNDRED, ZERO, parse_amount, percent_of, round_to_cents, to_non_negative, to_positive
from invoicing.customers.customer import Customer, CustomerTier


@dataclass(frozen=True)
class Coupon:
    """A promotion code that takes money off a document.

    A coupon takes off either a percentage, percent_off, or a fixed amount,
    amount_off. percent_off is above 0 and at most 100. It gives nothing when
    the amount it applies to is below minimum_subtotal. It is valid up to and
    including expires_on, if set, and from starts_on on, if set.

    max_discount caps what one document gets. eligible_tiers limits the coupon
    to customers of those tiers. An empty set means every tier. max_redemptions
    and max_per_customer limit how often a CouponBook hands the coupon out.
    """

    code: str
    percent_off: Decimal | None = None
    amount_off: Decimal | None = None
    minimum_subtotal: Decimal = ZERO
    expires_on: date | None = None
    starts_on: date | None = None
    max_discount: Decimal | None = None
    eligible_tiers: frozenset[CustomerTier] = frozenset()
    max_redemptions: int | None = None
    max_per_customer: int | None = None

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
        if self.starts_on is not None and self.expires_on is not None and self.expires_on < self.starts_on:
            raise ValueError("coupon expires before it starts")
        if self.max_discount is not None:
            object.__setattr__(self, "max_discount", to_positive(self.max_discount, "max_discount"))
        for field in ("max_redemptions", "max_per_customer"):
            limit = getattr(self, field)
            if limit is not None and (isinstance(limit, bool) or not isinstance(limit, int) or limit < 1):
                raise ValueError(f"{field} must be a whole number of 1 or more")
        object.__setattr__(self, "eligible_tiers", frozenset(self.eligible_tiers))
        object.__setattr__(self, "code", code)
        object.__setattr__(self, "minimum_subtotal", to_non_negative(self.minimum_subtotal, "minimum_subtotal"))

    @classmethod
    def parse(cls, text: str) -> "Coupon":
        """Read a coupon from a short text such as "SAVE10: 10% off from 50.00 until 2026-12-31" or "FIVE: 5.00 off".

        The text names the code, then the discount as a percent or an amount,
        and then, in any order, "from AMOUNT" for the minimum subtotal,
        "at most AMOUNT" for the cap, "until DAY" for the last day and
        "starting DAY" for the first day. describe() writes the same form.

        Raises:
            ValueError: If the text does not follow this form.
        """
        match = _COUPON_PATTERN.fullmatch(" ".join(text.split()))
        if match is None:
            raise ValueError(f"not a coupon: {text!r}")
        code, percent, amount, rest = match.groups()
        options = {"minimum_subtotal": ZERO, "max_discount": None, "expires_on": None, "starts_on": None}
        for key, value in _COUPON_OPTION.findall(rest or ""):
            if key == "from":
                options["minimum_subtotal"] = parse_amount(value)
            elif key == "at most":
                options["max_discount"] = parse_amount(value)
            elif key == "until":
                options["expires_on"] = date.fromisoformat(value)
            else:
                options["starts_on"] = date.fromisoformat(value)
        return cls(
            code,
            percent_off=Decimal(percent) if percent else None,
            amount_off=parse_amount(amount) if amount else None,
            **options,
        )

    def is_expired_on(self, day: date) -> bool:
        return self.expires_on is not None and day > self.expires_on

    def is_started_on(self, day: date) -> bool:
        return self.starts_on is None or day >= self.starts_on

    def is_valid_on(self, day: date) -> bool:
        """Return True if the coupon has started and has not expired on a day."""
        return self.is_started_on(day) and not self.is_expired_on(day)

    def allows(self, customer: Customer | None) -> bool:
        """Return True if the customer may use the coupon.

        A coupon without tier limits is open to everyone, also to documents
        without a customer. A coupon with tier limits needs a customer of one
        of those tiers.
        """
        if not self.eligible_tiers:
            return True
        return customer is not None and customer.tier in self.eligible_tiers

    def describe(self) -> str:
        """Return the coupon as a short text, such as "SAVE10: 10% off from 50.00"."""
        what = f"{self.percent_off.normalize():f}% off" if self.percent_off is not None else f"{self.amount_off} off"
        minimum = f" from {self.minimum_subtotal}" if self.minimum_subtotal else ""
        cap = f", at most {self.max_discount}" if self.max_discount is not None else ""
        until = f" until {self.expires_on.isoformat()}" if self.expires_on is not None else ""
        starting = f" starting {self.starts_on.isoformat()}" if self.starts_on is not None else ""
        return f"{self.code}: {what}{minimum}{cap}{until}{starting}"

    def discount_for(self, amount: Decimal) -> Decimal:
        """Return how much the coupon takes off amount, rounded to cents.

        The discount is never more than amount itself.
        """
        if amount < self.minimum_subtotal:
            return ZERO
        if self.percent_off is not None:
            discount = percent_of(amount, self.percent_off)
        else:
            discount = round_to_cents(min(self.amount_off, amount))
        if self.max_discount is not None:
            discount = min(discount, self.max_discount)
        return discount


_COUPON_PATTERN = re.compile(r"([A-Za-z0-9_-]+): (?:(\d+(?:\.\d+)?)% off|(\d+(?:\.\d+)?) off)((?:,? (?:from|at most|until|starting) \d(?:[\d.,-]*\d)?)*)")
_COUPON_OPTION = re.compile(r"(from|at most|until|starting) (\d(?:[\d.,-]*\d)?)")


def attach_coupon(current: Coupon | None, new: Coupon, day: date, customer: Customer | None = None) -> Coupon:
    """Return the coupon a document holds after it takes new on day.

    A document takes at most one coupon, and only while the coupon is valid.

    Args:
        current: The coupon the document holds now, if any.
        new: The coupon to attach.
        day: The date of the document.
        customer: The customer of the document. Coupons for some tiers check it.

    Raises:
        CouponError: If the document holds a coupon already, new is expired or
            not started on day, or the customer may not use it.
    """
    if current is not None:
        raise CouponError(f"coupon {current.code} is already applied")
    if new.is_expired_on(day):
        raise CouponError(f"coupon {new.code} expired on {new.expires_on}")
    if not new.is_started_on(day):
        raise CouponError(f"coupon {new.code} starts on {new.starts_on}")
    if not new.allows(customer):
        raise CouponError(f"coupon {new.code} is not open to this customer")
    return new


class CouponBook:
    """The coupons a business has issued, and how often each was redeemed.

    attach_coupon checks a coupon against one document. The book checks it
    against all documents: redeem hands a coupon out only while it has
    redemptions left, in total and for the customer.
    """

    def __init__(self, coupons: Iterable[Coupon] = ()) -> None:
        self._coupons: dict[str, Coupon] = {}
        self._redemptions: list[tuple[str, str]] = []
        for coupon in coupons:
            self.add(coupon)

    def add(self, coupon: Coupon) -> None:
        """Add a coupon. Raise CouponError if the book has a coupon with this code."""
        if coupon.code in self._coupons:
            raise CouponError(f"coupon {coupon.code} exists already")
        self._coupons[coupon.code] = coupon

    def get(self, code: str) -> Coupon:
        """Return the coupon with this code, ignoring case. Raise CouponError if there is none."""
        try:
            return self._coupons[code.strip().upper()]
        except KeyError:
            raise CouponError(f"unknown coupon {code.strip().upper()}") from None

    def redemptions(self, code: str, customer_id: str | None = None) -> int:
        """Return how often a coupon was redeemed, by all customers or by one."""
        coupon = self.get(code)
        return sum(
            1 for used, who in self._redemptions if used == coupon.code and (customer_id is None or who == customer_id)
        )

    def redeem(self, code: str, customer: Customer, day: date) -> Coupon:
        """Hand a coupon out to a customer on a day and count it.

        Raises:
            CouponError: If the code is unknown, the coupon is not valid on the
                day, the customer may not use it, or a redemption limit is reached.
        """
        coupon = self.get(code)
        if not coupon.is_valid_on(day):
            raise CouponError(f"coupon {coupon.code} is not valid on {day}")
        if not coupon.allows(customer):
            raise CouponError(f"coupon {coupon.code} is not open to customer {customer.customer_id}")
        if coupon.max_redemptions is not None and self.redemptions(code) >= coupon.max_redemptions:
            raise CouponError(f"coupon {coupon.code} is used up")
        if coupon.max_per_customer is not None and self.redemptions(code, customer.customer_id) >= coupon.max_per_customer:
            raise CouponError(f"customer {customer.customer_id} used coupon {coupon.code} too often")
        self._redemptions.append((coupon.code, customer.customer_id))
        return coupon

    def expiring_between(self, first: date, last: date) -> tuple[Coupon, ...]:
        """Return the coupons whose last valid day is from first to last, both days included, soonest first."""
        found = [coupon for coupon in self._coupons.values() if coupon.expires_on is not None and first <= coupon.expires_on <= last]
        return tuple(sorted(found, key=lambda coupon: (coupon.expires_on, coupon.code)))

    def usage_report(self) -> tuple[tuple[str, int, int | None], ...]:
        """Return how often each coupon was redeemed as triples of code, redemptions and the limit, most used first.

        The limit is None for a coupon without a limit. Ties are sorted by code.
        """
        rows = [(coupon.code, self.redemptions(coupon.code), coupon.max_redemptions) for coupon in self._coupons.values()]
        return tuple(sorted(rows, key=lambda row: (-row[1], row[0])))

    def purge_expired(self, day: date) -> tuple[Coupon, ...]:
        """Take the coupons that expired before a day out of the book and return them. Redemptions are kept for the report."""
        expired = tuple(coupon for coupon in self._coupons.values() if coupon.is_expired_on(day))
        for coupon in expired:
            del self._coupons[coupon.code]
        return expired

    def valid_on(self, day: date) -> tuple[Coupon, ...]:
        """Return the coupons that are valid on a day and not used up, in the order added."""
        return tuple(
            coupon
            for coupon in self._coupons.values()
            if coupon.is_valid_on(day)
            and (coupon.max_redemptions is None or self.redemptions(coupon.code) < coupon.max_redemptions)
        )

    def __contains__(self, code: object) -> bool:
        return isinstance(code, str) and code.strip().upper() in self._coupons

    def __len__(self) -> int:
        return len(self._coupons)


def generate_coupons(prefix: str, count: int, *, start: int = 1, width: int = 4, **terms) -> tuple[Coupon, ...]:
    """Make a batch of coupons that share their terms and have numbered codes: SPRING-0001, SPRING-0002 and so on.

    Give each code to one customer to make the coupons single use. terms are
    the other arguments of Coupon, such as percent_off=Decimal("10").

    Raises:
        ValueError: If count is below one or start is below one.
    """
    if count < 1 or start < 1:
        raise ValueError("count and start must be at least 1")
    return tuple(Coupon(f"{prefix}{number:0{width}d}", **terms) for number in range(start, start + count))
