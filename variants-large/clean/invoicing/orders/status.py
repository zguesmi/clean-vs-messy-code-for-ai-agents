"""Order status and the changes between statuses."""

from dataclasses import dataclass
from datetime import date
from enum import Enum

from invoicing.core.errors import OrderError


class OrderStatus(Enum):
    """Where an order is in its life.

    A new order is a DRAFT. Confirming it makes it CONFIRMED. Shipping some of
    its goods makes it PARTLY_SHIPPED, and shipping all of them makes it
    SHIPPED. A DRAFT or CONFIRMED order can be CANCELLED.
    """

    DRAFT = "draft"
    CONFIRMED = "confirmed"
    PARTLY_SHIPPED = "partly shipped"
    SHIPPED = "shipped"
    CANCELLED = "cancelled"

    @property
    def is_final(self) -> bool:
        """True when no further change is possible."""
        return not ALLOWED_CHANGES[self]

    @property
    def accepts_shipments(self) -> bool:
        """True when goods can ship: the order is confirmed or partly shipped."""
        return self in (OrderStatus.CONFIRMED, OrderStatus.PARTLY_SHIPPED)

    @property
    def accepts_edits(self) -> bool:
        """True while lines and the coupon can change: the order is a draft."""
        return self is OrderStatus.DRAFT

    @property
    def description(self) -> str:
        """What the status means, in a sentence for staff and customers."""
        return STATUS_DESCRIPTIONS[self]


ALLOWED_CHANGES = {
    OrderStatus.DRAFT: {OrderStatus.CONFIRMED, OrderStatus.CANCELLED},
    OrderStatus.CONFIRMED: {OrderStatus.PARTLY_SHIPPED, OrderStatus.SHIPPED, OrderStatus.CANCELLED},
    OrderStatus.PARTLY_SHIPPED: {OrderStatus.PARTLY_SHIPPED, OrderStatus.SHIPPED},
    OrderStatus.SHIPPED: set(),
    OrderStatus.CANCELLED: set(),
}

STATUS_DESCRIPTIONS = {
    OrderStatus.DRAFT: "The customer can still change the order.",
    OrderStatus.CONFIRMED: "The order is checked and frozen. Nothing has shipped.",
    OrderStatus.PARTLY_SHIPPED: "Some goods have shipped. The rest is on backorder.",
    OrderStatus.SHIPPED: "Everything that was ordered has shipped, or was cancelled with the backorder.",
    OrderStatus.CANCELLED: "The order was cancelled. Nothing more happens to it.",
}


@dataclass(frozen=True)
class StatusChange:
    """An order moved to a status on a day."""

    status: OrderStatus
    changed_on: date


def can_change(current: OrderStatus, new: OrderStatus) -> bool:
    """Return True if an order may change from current to new."""
    return new in ALLOWED_CHANGES[current]


def next_statuses(current: OrderStatus) -> tuple[OrderStatus, ...]:
    """Return the statuses an order may change to from current, in the order of OrderStatus."""
    return tuple(status for status in OrderStatus if can_change(current, status))


def require_change(current: OrderStatus, new: OrderStatus) -> None:
    """Raise OrderError if an order may not change from current to new."""
    if not can_change(current, new):
        raise OrderError(f"an order that is {current.value} cannot become {new.value}")


def days_in_status(history: tuple[StatusChange, ...], status: OrderStatus, today: date) -> int:
    """Return how many days an order spent in a status, counting up to today for the status it is in now.

    An order that was never in the status has spent zero days. When the order
    enters a status more than once, as a partly shipped order does, the days
    of every stay add up.
    """
    total = 0
    for index, change in enumerate(history):
        if change.status is not status:
            continue
        left = history[index + 1].changed_on if index + 1 < len(history) else today
        total += max((left - change.changed_on).days, 0)
    return total


class QuoteStatus(Enum):
    """Where a quote is in its life.

    A new quote is a DRAFT. Sending it makes it SENT. The customer then
    accepts it, which makes it ACCEPTED, or declines it, which makes it
    DECLINED. A SENT quote that is not accepted by its last valid day is
    EXPIRED.
    """

    DRAFT = "draft"
    SENT = "sent"
    ACCEPTED = "accepted"
    DECLINED = "declined"
    EXPIRED = "expired"


QUOTE_CHANGES = {
    QuoteStatus.DRAFT: {QuoteStatus.SENT},
    QuoteStatus.SENT: {QuoteStatus.ACCEPTED, QuoteStatus.DECLINED, QuoteStatus.EXPIRED},
    QuoteStatus.ACCEPTED: set(),
    QuoteStatus.DECLINED: set(),
    QuoteStatus.EXPIRED: set(),
}


def require_quote_change(current: QuoteStatus, new: QuoteStatus) -> None:
    """Raise OrderError if a quote may not change from current to new."""
    if new not in QUOTE_CHANGES[current]:
        raise OrderError(f"a quote that is {current.value} cannot become {new.value}")
