"""Credit limits: how much a customer may owe on one order."""

from dataclasses import dataclass
from decimal import Decimal

from invoicing.core.errors import CreditLimitError
from invoicing.core.money import ZERO, format_amount, to_non_negative
from invoicing.customers.customer import Customer, CustomerTier

# Limit per tier for customers without a limit of their own.
TIER_CREDIT_LIMITS = {
    CustomerTier.STANDARD: Decimal("1000.00"),
    CustomerTier.SILVER: Decimal("5000.00"),
    CustomerTier.GOLD: Decimal("20000.00"),
}


def credit_limit_for(customer: Customer) -> Decimal:
    """Return the most the customer may owe on one order.

    A limit set on the customer wins over the limit of the customer's tier.
    """
    if customer.credit_limit is not None:
        return customer.credit_limit
    return TIER_CREDIT_LIMITS[customer.tier]


# Share of the limit from which a check gives a warning.
WARNING_UTILIZATION = Decimal("0.8")


@dataclass(frozen=True)
class CreditCheck:
    """What a new order does to the credit of a customer.

    outstanding is what the customer already owes. requested is the total of
    the new order. The exposure is both together, and it must stay within the
    limit.
    """

    limit: Decimal
    outstanding: Decimal
    requested: Decimal

    @property
    def exposure(self) -> Decimal:
        return self.outstanding + self.requested

    @property
    def available(self) -> Decimal:
        """Room left under the limit. Never below zero."""
        return max(self.limit - self.exposure, ZERO)

    @property
    def utilization(self) -> Decimal | None:
        """The exposure as a fraction of the limit, or None when the limit is zero."""
        if self.limit == 0:
            return None
        return self.exposure / self.limit

    @property
    def status(self) -> str:
        """"over" above the limit, "warning" from 80 percent of it, else "ok"."""
        if self.exposure > self.limit:
            return "over"
        if self.utilization is not None and self.utilization >= WARNING_UTILIZATION:
            return "warning"
        return "ok"


def credit_check(customer: Customer, order_total: Decimal, outstanding: Decimal = ZERO) -> CreditCheck:
    """Return how an order of order_total changes the credit of a customer.

    Args:
        customer: The customer who orders.
        order_total: The total of the new order.
        outstanding: What the customer already owes. Zero by default.

    Raises:
        ValueError: If outstanding is below zero.
    """
    return CreditCheck(credit_limit_for(customer), to_non_negative(outstanding, "outstanding"), order_total)


def check_new_order(customer: Customer, order_total: Decimal, outstanding: Decimal = ZERO) -> None:
    """Raise CreditLimitError if the order and what the customer already owes are above the limit.

    An order that brings the customer exactly to the limit passes.
    """
    check = credit_check(customer, order_total, outstanding)
    if check.status == "over":
        raise CreditLimitError(
            f"order total {format_amount(order_total)} with {format_amount(check.outstanding)} outstanding "
            f"is above the credit limit {format_amount(check.limit)} of customer {customer.customer_id}"
        )
