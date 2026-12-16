"""Credit limits: how much a customer may owe, and when the limit should change."""

from dataclasses import dataclass
from decimal import Decimal

from invoicing.core.errors import CreditLimitError
from invoicing.core.money import ZERO, format_amount, round_to_cents, to_non_negative
from invoicing.customers.customer import Customer, CustomerTier

# Limit per tier for customers without a limit of their own.
TIER_CREDIT_LIMITS = {
    CustomerTier.STANDARD: Decimal("1000.00"),
    CustomerTier.SILVER: Decimal("5000.00"),
    CustomerTier.GOLD: Decimal("20000.00"),
}

# Share of the limit from which a check gives a warning.
WARNING_UTILIZATION = Decimal("0.8")

# A review needs at least this many settled invoices before it raises a limit.
MIN_SETTLED_INVOICES_FOR_RAISE = 6
# A review raises a limit by this factor, and lowers it by the other one.
RAISE_FACTOR = Decimal("1.25")
CUT_FACTOR = Decimal("0.5")
# A customer who takes longer than the payment terms plus this many days is a slow payer.
SLOW_PAYER_MARGIN_DAYS = Decimal("10")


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


@dataclass(frozen=True)
class CreditReview:
    """A suggestion to change the credit limit of a customer, with the reason for it.

    action is "raise", "cut" or "keep". suggested_limit equals current_limit for "keep".
    """

    customer_id: str
    current_limit: Decimal
    suggested_limit: Decimal
    action: str
    reason: str


def credit_limit_for(customer: Customer) -> Decimal:
    """Return the most the customer may owe on one order.

    A limit set on the customer wins over the limit of the customer's tier.
    """
    if customer.credit_limit is not None:
        return customer.credit_limit
    return TIER_CREDIT_LIMITS[customer.tier]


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


def review_credit_limit(
    customer: Customer,
    *,
    settled_invoices: int,
    average_days_to_pay: Decimal | None,
    overdue_total: Decimal,
    payment_terms_days: int = 30,
) -> CreditReview:
    """Suggest a new credit limit from how the customer has paid.

    The limit is cut by half when the customer has overdue invoices. It is
    raised by a quarter, rounded to cents, when the customer settled at least
    six invoices, none is overdue, and the customer pays within the payment
    terms plus ten days. A slow payer keeps the limit. So does a customer with
    too little history.

    Args:
        customer: The customer to review.
        settled_invoices: How many invoices the customer has paid in full.
        average_days_to_pay: The average days the customer took, or None without history.
        overdue_total: What the customer owes past the due date.
        payment_terms_days: The days the customer has to pay.
    """
    limit = credit_limit_for(customer)
    if overdue_total > 0:
        cut = round_to_cents(limit * CUT_FACTOR)
        return CreditReview(customer.customer_id, limit, cut, "cut", f"{format_amount(overdue_total)} is overdue")
    if settled_invoices < MIN_SETTLED_INVOICES_FOR_RAISE or average_days_to_pay is None:
        return CreditReview(customer.customer_id, limit, limit, "keep", "too little payment history")
    if average_days_to_pay > payment_terms_days + SLOW_PAYER_MARGIN_DAYS:
        return CreditReview(customer.customer_id, limit, limit, "keep", f"pays in {average_days_to_pay} days on average")
    raised = round_to_cents(limit * RAISE_FACTOR)
    return CreditReview(customer.customer_id, limit, raised, "raise", f"{settled_invoices} invoices paid in {average_days_to_pay} days on average")


# A suggested limit is this share of the revenue of the last twelve months.
SPEND_SHARE_FOR_LIMIT = Decimal("0.25")


def suggest_limit_from_spend(customer: Customer, trailing_spend: Decimal) -> Decimal:
    """Suggest a credit limit for a customer from what the customer bought over the last twelve months.

    The limit is a quarter of that spend, rounded to cents. It is never below the
    limit of the customer's tier. The limit that is set on the customer
    wins, so a customer with a limit of its own gets that one back.
    """
    if customer.credit_limit is not None:
        return customer.credit_limit
    floor = TIER_CREDIT_LIMITS[customer.tier]
    return max(round_to_cents(trailing_spend * SPEND_SHARE_FOR_LIMIT), floor)
