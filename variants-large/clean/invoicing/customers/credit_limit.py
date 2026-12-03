"""Credit limits: how much a customer may owe on one order."""

from decimal import Decimal

from invoicing.core.errors import CreditLimitError
from invoicing.core.money import format_amount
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


def check_new_order(customer: Customer, order_total: Decimal) -> None:
    """Raise CreditLimitError if order_total is above the customer's limit.

    An order that is exactly at the limit passes.
    """
    limit = credit_limit_for(customer)
    if order_total > limit:
        raise CreditLimitError(
            f"order total {format_amount(order_total)} is above the credit limit "
            f"{format_amount(limit)} of customer {customer.customer_id}"
        )
