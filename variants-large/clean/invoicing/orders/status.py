"""Order status and the changes between statuses."""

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


ALLOWED_CHANGES = {
    OrderStatus.DRAFT: {OrderStatus.CONFIRMED, OrderStatus.CANCELLED},
    OrderStatus.CONFIRMED: {OrderStatus.PARTLY_SHIPPED, OrderStatus.SHIPPED, OrderStatus.CANCELLED},
    OrderStatus.PARTLY_SHIPPED: {OrderStatus.PARTLY_SHIPPED, OrderStatus.SHIPPED},
    OrderStatus.SHIPPED: set(),
    OrderStatus.CANCELLED: set(),
}


def can_change(current: OrderStatus, new: OrderStatus) -> bool:
    """Return True if an order may change from current to new."""
    return new in ALLOWED_CHANGES[current]


def require_change(current: OrderStatus, new: OrderStatus) -> None:
    """Raise OrderError if an order may not change from current to new."""
    if not can_change(current, new):
        raise OrderError(f"an order that is {current.value} cannot become {new.value}")
