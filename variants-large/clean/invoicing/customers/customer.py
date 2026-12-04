"""Customers who receive invoices."""

import dataclasses
import re
from dataclasses import dataclass
from decimal import Decimal
from enum import Enum

from invoicing.core.money import to_non_negative
from invoicing.customers.address import Address

_EMAIL = re.compile(r"[^@\s]+@[^@\s]+\.[^@\s.]+")
_VAT_ID = re.compile(r"[A-Z]{2}[A-Z0-9]{2,12}")
_VAT_SEPARATORS = re.compile(r"[ .\-]")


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
    customer's tier applies. email is where documents go. vat_id is the
    customer's VAT number with its two-letter country prefix, such as
    "DE123456789". It is stored upper case without spaces, dots or hyphens.
    """

    customer_id: str
    name: str
    address: Address
    tier: CustomerTier = CustomerTier.STANDARD
    tax_exempt: bool = False
    credit_limit: Decimal | None = None
    email: str = ""
    vat_id: str = ""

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
        object.__setattr__(self, "email", _clean_email(self.email))
        object.__setattr__(self, "vat_id", _clean_vat_id(self.vat_id))

    @property
    def vat_country(self) -> str:
        """The country prefix of the VAT ID, or an empty text without a VAT ID."""
        return self.vat_id[:2]

    @property
    def display_name(self) -> str:
        """The name with the customer ID, as documents and reports show it."""
        return f"{self.name} ({self.customer_id})"

    def with_tier(self, tier: CustomerTier) -> "Customer":
        """Return a copy of the customer in another tier."""
        return dataclasses.replace(self, tier=tier)

    def with_credit_limit(self, credit_limit: Decimal | None) -> "Customer":
        """Return a copy with another credit limit. None goes back to the limit of the tier."""
        return dataclasses.replace(self, credit_limit=credit_limit)


def _clean_email(text: str) -> str:
    email = text.strip().lower()
    if email and not _EMAIL.fullmatch(email):
        raise ValueError(f"not an email address: {text!r}")
    return email


def _clean_vat_id(text: str) -> str:
    vat_id = _VAT_SEPARATORS.sub("", text).upper()
    if vat_id and not _VAT_ID.fullmatch(vat_id):
        raise ValueError(f"not a VAT ID: {text!r}")
    return vat_id
