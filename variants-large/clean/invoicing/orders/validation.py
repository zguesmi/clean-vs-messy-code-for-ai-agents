"""Checks an order passes before it is confirmed."""

from decimal import Decimal
from typing import TYPE_CHECKING

from invoicing.core.errors import OrderError
from invoicing.core.money import ZERO
from invoicing.customers.credit_limit import check_new_order

if TYPE_CHECKING:
    from invoicing.orders.order import Order


def validate_order(order: "Order", outstanding: Decimal = ZERO) -> None:
    """Raise if the order cannot be confirmed.

    An order needs at least one line. Every line needs a SKU, because shipments
    name goods by SKU. The total of the order may not be above the credit
    limit of its customer, together with what the customer already owes.

    Raises:
        OrderError: If the order has no lines or a line has no SKU.
        CreditLimitError: If the total is above the credit limit.
    """
    if not order.line_items:
        raise OrderError("an order needs at least one line")
    for line in order.line_items:
        if not line.sku:
            raise OrderError(f"line {line.description!r} has no SKU")
    check_new_order(order.customer, order.total, outstanding)
