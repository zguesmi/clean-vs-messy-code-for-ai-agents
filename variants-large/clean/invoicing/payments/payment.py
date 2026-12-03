"""Payments: money received from a customer."""

from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal

from invoicing.core.money import to_positive


@dataclass(frozen=True)
class Payment:
    """Money a customer paid on one day.

    reference is free text that links the payment to a bank booking.
    """

    customer_id: str
    amount: Decimal
    received_on: date
    reference: str = field(default="", kw_only=True)

    def __post_init__(self) -> None:
        customer_id = self.customer_id.strip()
        if not customer_id:
            raise ValueError("customer_id must not be empty")
        object.__setattr__(self, "customer_id", customer_id)
        object.__setattr__(self, "amount", to_positive(self.amount, "amount"))
        object.__setattr__(self, "reference", self.reference.strip())
