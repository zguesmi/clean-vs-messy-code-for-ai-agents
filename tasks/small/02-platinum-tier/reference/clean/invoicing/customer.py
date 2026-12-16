"""Customers and their billing addresses."""

from dataclasses import dataclass
from enum import Enum


class CustomerTier(Enum):
    """Loyalty tier. The tier sets the customer's discount and payment terms."""

    STANDARD = "standard"
    SILVER = "silver"
    GOLD = "gold"
    PLATINUM = "platinum"


@dataclass(frozen=True)
class Address:
    """Billing address, reduced to what tax rules need.

    country is a two-letter country code such as "DE" or "US". region is an
    optional state or province code such as "CA". Both are stored in upper case.
    """

    country: str
    region: str = ""

    def __post_init__(self) -> None:
        country = self.country.strip().upper()
        if len(country) != 2 or not country.isalpha():
            raise ValueError(f"country must be a two-letter code, got {self.country!r}")
        object.__setattr__(self, "country", country)
        object.__setattr__(self, "region", self.region.strip().upper())


@dataclass(frozen=True)
class Customer:
    """A customer who receives invoices.

    A tax_exempt customer pays no tax on any invoice.
    """

    customer_id: str
    name: str
    address: Address
    tier: CustomerTier = CustomerTier.STANDARD
    tax_exempt: bool = False

    def __post_init__(self) -> None:
        customer_id = self.customer_id.strip()
        name = self.name.strip()
        if not customer_id:
            raise ValueError("customer_id must not be empty")
        if not name:
            raise ValueError("name must not be empty")
        object.__setattr__(self, "customer_id", customer_id)
        object.__setattr__(self, "name", name)
