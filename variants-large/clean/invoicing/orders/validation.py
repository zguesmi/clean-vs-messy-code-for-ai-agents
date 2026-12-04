"""Checks an order passes before it is confirmed."""

from decimal import Decimal
from typing import TYPE_CHECKING

from invoicing.core.errors import OrderError
from invoicing.core.money import ZERO
from invoicing.customers.credit_limit import check_new_order

if TYPE_CHECKING:
    from invoicing.orders.order import Order

# An order has at most this many lines, and a line at most this many units.
MAX_LINES = 100
MAX_LINE_QUANTITY = 9999


def validate_order(order: "Order", outstanding: Decimal = ZERO) -> None:
    """Raise if the order cannot be confirmed.

    An order needs at least one line, and at most MAX_LINES. Every line needs a
    SKU, because shipments name goods by SKU, and at most MAX_LINE_QUANTITY
    units. Lines of a SKU that is sold in multiples or from a minimum quantity
    must follow that rule for the total quantity of the SKU. The total of the
    order may not be above the credit limit of its customer, together with
    what the customer already owes.

    Raises:
        OrderError: If a check about the lines fails.
        CreditLimitError: If the total is above the credit limit.
    """
    _check_lines(order)
    _check_quantities(order)
    check_new_order(order.customer, order.total, outstanding)


def _check_lines(order: "Order") -> None:
    if not order.line_items:
        raise OrderError("an order needs at least one line")
    if len(order.line_items) > MAX_LINES:
        raise OrderError(f"an order has at most {MAX_LINES} lines, got {len(order.line_items)}")
    for line in order.line_items:
        if not line.sku:
            raise OrderError(f"line {line.description!r} has no SKU")
        if line.quantity > MAX_LINE_QUANTITY:
            raise OrderError(f"line {line.description!r} has more than {MAX_LINE_QUANTITY} units")


def _check_quantities(order: "Order") -> None:
    for sku, product in order.known_products.items():
        problem = product.quantity_problem(order.quantity_of(sku))
        if problem:
            raise OrderError(problem)
