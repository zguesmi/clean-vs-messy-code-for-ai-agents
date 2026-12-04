"""Customers who receive invoices."""

import dataclasses
import json
import re
from dataclasses import dataclass
from decimal import Decimal
from enum import Enum

from invoicing.core.money import to_non_negative
from invoicing.customers.address import Address

_EMAIL = re.compile(r"[^@\s]+@[^@\s]+\.[^@\s.]+")
_VAT_ID = re.compile(r"[A-Z]{2}[A-Z0-9]{2,12}")

# The part of a VAT ID after the country prefix, by country. Countries that are not listed accept any 2 to 12 letters and digits.
VAT_ID_FORMATS = {
    "AT": re.compile(r"U\d{8}"),
    "BE": re.compile(r"[01]\d{9}"),
    "BG": re.compile(r"\d{9,10}"),
    "CZ": re.compile(r"\d{8,10}"),
    "DE": re.compile(r"\d{9}"),
    "DK": re.compile(r"\d{8}"),
    "ES": re.compile(r"[A-Z0-9]\d{7}[A-Z0-9]"),
    "FI": re.compile(r"\d{8}"),
    "FR": re.compile(r"[A-Z0-9]{2}\d{9}"),
    "GB": re.compile(r"\d{9}|\d{12}|GD\d{3}|HA\d{3}"),
    "IE": re.compile(r"\d[A-Z0-9+*]\d{5}[A-Z]{1,2}"),
    "IT": re.compile(r"\d{11}"),
    "NL": re.compile(r"\d{9}B\d{2}"),
    "PL": re.compile(r"\d{10}"),
    "PT": re.compile(r"\d{9}"),
    "SE": re.compile(r"\d{12}"),
}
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

    @property
    def is_business(self) -> bool:
        """True when the customer has a VAT ID. Customers without one are treated as consumers."""
        return bool(self.vat_id)

    @property
    def short_name(self) -> str:
        """The first word of the name. Letters at the end of a long word are cut at 12 characters."""
        word = self.name.split()[0]
        return word if len(word) <= 12 else word[:11] + "."

    @property
    def initials(self) -> str:
        """The first letters of the words of the name in upper case, at most three: "Acme Trading Ltd" is "ATL"."""
        return "".join(word[0].upper() for word in self.name.split() if word[0].isalnum())[:3]

    def contact_line(self) -> str:
        """Return the customer as one line for letters and emails: name, email and the postal line."""
        parts = [self.name, self.email, self.address.one_line()]
        return " | ".join(part for part in parts if part)

    def to_dict(self) -> dict[str, object]:
        """Return the customer as a dict of plain values. from_dict reads it back."""
        return {
            "customer_id": self.customer_id,
            "name": self.name,
            "address": {
                "country": self.address.country,
                "region": self.address.region,
                "street": self.address.street,
                "city": self.address.city,
                "postal_code": self.address.postal_code,
            },
            "tier": self.tier.value,
            "tax_exempt": self.tax_exempt,
            "credit_limit": None if self.credit_limit is None else str(self.credit_limit),
            "email": self.email,
            "vat_id": self.vat_id,
        }

    def to_json(self) -> str:
        """Return the customer as JSON text with the keys of to_dict, sorted, indented by two spaces."""
        return json.dumps(self.to_dict(), indent=2, sort_keys=True)

    @classmethod
    def from_json(cls, text: str) -> "Customer":
        """Make a customer from JSON text that to_json gives. Raise ValueError if the text is not a JSON object."""
        try:
            data = json.loads(text)
        except json.JSONDecodeError as error:
            raise ValueError(f"not valid JSON: {error}") from None
        if not isinstance(data, dict):
            raise ValueError("a customer in JSON is an object")
        return cls.from_dict(data)

    @classmethod
    def from_dict(cls, data: dict[str, object]) -> "Customer":
        """Make a customer from the dict that to_dict gives.

        Raises:
            ValueError: If customer_id, name or the address is missing, or a value is not valid.
        """
        address = data.get("address")
        for field in ("customer_id", "name"):
            if field not in data:
                raise ValueError(f"customer is missing {field}")
        if not isinstance(address, dict) or "country" not in address:
            raise ValueError("customer is missing an address with a country")
        limit = data.get("credit_limit")
        return cls(
            str(data["customer_id"]),
            str(data["name"]),
            Address(
                str(address["country"]),
                str(address.get("region", "")),
                str(address.get("street", "")),
                str(address.get("city", "")),
                str(address.get("postal_code", "")),
            ),
            CustomerTier(str(data.get("tier", "standard"))),
            bool(data.get("tax_exempt", False)),
            None if limit in (None, "") else Decimal(str(limit)),
            str(data.get("email", "")),
            str(data.get("vat_id", "")),
        )

    def anonymized(self) -> "Customer":
        """Return a copy without personal data, for customers who ask to be forgotten.

        The name becomes "Former customer" and the customer ID stays, so old
        documents still match. Email and address details go. Country and
        region stay, because tax rules need them. Tier, limit, VAT ID and
        tax exemption stay because the accounts need them.
        """
        return dataclasses.replace(
            self,
            name="Former customer",
            address=Address(self.address.country, self.address.region),
            email="",
        )

    def matches(self, text: str) -> bool:
        """Return True if the text is part of the ID, name, email or VAT ID, ignoring case and spaces at the ends."""
        needle = text.strip().casefold()
        return any(needle in field.casefold() for field in (self.customer_id, self.name, self.email, self.vat_id))

    def with_email(self, email: str) -> "Customer":
        """Return a copy of the customer with another email address. An empty text removes it."""
        return dataclasses.replace(self, email=email)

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
    format_ = VAT_ID_FORMATS.get(vat_id[:2])
    if vat_id and format_ is not None and not format_.fullmatch(vat_id[2:]):
        raise ValueError(f"not a VAT ID of {vat_id[:2]}: {text!r}")
    return vat_id
