"""Checks an order passes before it is confirmed."""

from collections.abc import Iterable
from dataclasses import dataclass
from decimal import Decimal
from typing import TYPE_CHECKING

from invoicing.core.errors import OrderError
from invoicing.core.money import ZERO
from invoicing.customers.credit_limit import check_new_order, credit_check

if TYPE_CHECKING:
    from invoicing.orders.order import Order

# An order has at most this many lines, and a line at most this many units.
MAX_LINES = 100
MAX_LINE_QUANTITY = 9999

ERROR = "error"
WARNING = "warning"
CREDIT_LIMIT_CODE = "credit_limit"


@dataclass(frozen=True)
class OrderProblem:
    """Something wrong with an order, or something worth a second look.

    An error stops the order from being confirmed. A warning does not.
    code names the check, so programs can react to it.
    """

    severity: str
    code: str
    message: str

    @property
    def is_error(self) -> bool:
        return self.severity == ERROR


def validate_order(order: "Order", outstanding: Decimal = ZERO) -> None:
    """Raise if the order cannot be confirmed.

    An order needs at least one line, and at most MAX_LINES. Every line needs a
    SKU, because shipments name goods by SKU, and at most MAX_LINE_QUANTITY
    units. Lines of a SKU that is sold in multiples or from a minimum quantity
    must follow that rule for the total quantity of the SKU. The total of the
    order may not be above the credit limit of its customer, together with
    what the customer already owes.

    Raises:
        OrderError: If a check about the lines fails. The message is that of the first error of order_problems.
        CreditLimitError: If the total is above the credit limit.
    """
    errors = [problem for problem in order_problems(order) if problem.is_error and problem.code != CREDIT_LIMIT_CODE]
    if errors:
        raise OrderError(errors[0].message)
    check_new_order(order.customer, order.total, outstanding)


def order_problems(order: "Order", outstanding: Decimal = ZERO) -> tuple[OrderProblem, ...]:
    """Return every problem of an order, errors first in the order they are checked, then warnings.

    Unlike validate_order, it does not stop at the first one. Staff use it to
    fix an order in one go. The credit limit shows as an error code
    "credit_limit" when the order is over the limit, and as a warning when it
    is at 80 percent of the limit or more.
    """
    problems = [*_line_errors(order), *_quantity_errors(order), *_credit_problems(order, outstanding), *_line_warnings(order)]
    return tuple(sorted(problems, key=lambda problem: not problem.is_error))


def _line_errors(order: "Order") -> list[OrderProblem]:
    problems = []
    if not order.line_items:
        problems.append(OrderProblem(ERROR, "no_lines", "an order needs at least one line"))
    if len(order.line_items) > MAX_LINES:
        problems.append(OrderProblem(ERROR, "too_many_lines", f"an order has at most {MAX_LINES} lines, got {len(order.line_items)}"))
    for line in order.line_items:
        if not line.sku:
            problems.append(OrderProblem(ERROR, "no_sku", f"line {line.description!r} has no SKU"))
        if line.quantity > MAX_LINE_QUANTITY:
            problems.append(OrderProblem(ERROR, "too_many_units", f"line {line.description!r} has more than {MAX_LINE_QUANTITY} units"))
    return problems


def _quantity_errors(order: "Order") -> list[OrderProblem]:
    problems = []
    for sku, product in order.known_products.items():
        problem = product.quantity_problem(order.quantity_of(sku))
        if problem:
            problems.append(OrderProblem(ERROR, "quantity_rule", problem))
    return problems


def _credit_problems(order: "Order", outstanding: Decimal) -> list[OrderProblem]:
    check = credit_check(order.customer, order.total, outstanding)
    if check.status == "over":
        return [OrderProblem(ERROR, CREDIT_LIMIT_CODE, f"exposure {check.exposure} is above the credit limit {check.limit}")]
    if check.status == "warning":
        return [OrderProblem(WARNING, "credit_warning", f"order uses {check.utilization * 100:.0f} percent of the credit limit")]
    return []


def _line_warnings(order: "Order") -> list[OrderProblem]:
    problems = []
    seen: set[str] = set()
    reported: set[str] = set()
    for line in order.line_items:
        if line.sku and line.sku in seen and line.sku not in reported:
            problems.append(OrderProblem(WARNING, "split_sku", f"SKU {line.sku} is on more than one line; merge the lines"))
            reported.add(line.sku)
        seen.add(line.sku)
        if line.is_free:
            problems.append(OrderProblem(WARNING, "free_line", f"line {line.description!r} is free"))
    return problems


def shipment_problem(order: "Order", sku: str, quantity: int) -> str | None:
    """Return why a shipment of a SKU could not ship now, or None when it could.

    The check does not ship anything. It tells staff in advance what ship would refuse.
    """
    if not order.status.accepts_shipments:
        return f"an order that is {order.status.value} cannot ship"
    key = sku.strip().upper()
    waiting = order.backorder.get(key, 0)
    if key not in order.quantities():
        return f"order has no SKU {key}"
    if quantity <= 0:
        return "quantity must be positive"
    if quantity > waiting:
        return f"cannot ship {quantity} of {key}, only {waiting} on backorder"
    return None


def nearest_allowed_quantity(minimum: int, multiple: int, wanted: int) -> int:
    """Return the smallest quantity from wanted up that follows the order rules of a product.

    The result is at least the minimum quantity and a multiple of the order multiple.
    """
    quantity = max(wanted, minimum)
    remainder = quantity % multiple
    return quantity if not remainder else quantity + multiple - remainder


def problem_counts(problems: Iterable[OrderProblem]) -> dict[str, int]:
    """Count problems by severity: the number of errors and of warnings. Both keys are always in the result."""
    counts = {ERROR: 0, WARNING: 0}
    for problem in problems:
        counts[problem.severity] += 1
    return counts
