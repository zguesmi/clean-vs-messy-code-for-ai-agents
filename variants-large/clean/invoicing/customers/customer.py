"""Customers who receive invoices."""

from dataclasses import dataclass
from decimal import Decimal
from enum import Enum

from invoicing.core.money import to_non_negative
from invoicing.customers.address import Address


class CustomerTier(Enum):
    """Loyalty tier. The tier sets the customer's discount and payment terms."""

    STANDARD = "standard"
    SILVER = "silver"
    GOLD = "gold"


@dataclass(frozen=True)
class Customer:
    """A customer who receives invoices.

    A tax_exempt customer pays no tax on any document. credit_limit is the
    most the customer may owe on one order. None means the limit of the
    customer's tier applies.
    """

    customer_id: str
    name: str
    address: Address
    tier: CustomerTier = CustomerTier.STANDARD
    tax_exempt: bool = False
    credit_limit: Decimal | None = None

    def __post_init__(self) -> None:
        customer_id = self.customer_id.strip()
        name = self.name.strip()
        if not customer_id:
            raise ValueError("customer_id must not be empty")
        if not name:
            raise ValueError("name must not be empty")
        if self.credit_limit is not None:
            object.__setattr__(self, "credit_limit", to_non_negative(self.credit_limit, "credit_limit"))
        object.__setattr__(self, "customer_id", customer_id)
        object.__setattr__(self, "name", name)
