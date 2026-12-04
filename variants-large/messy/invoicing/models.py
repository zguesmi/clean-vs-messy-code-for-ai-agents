import dataclasses
import json
import re
from bisect import bisect_right
from collections.abc import Iterable, Iterator, Mapping, Sequence
from dataclasses import dataclass
from datetime import date, timedelta
from decimal import Decimal
from enum import Enum

from invoicing.utils import (
    HUNDRED,
    ZERO,
    allocate_amount,
    average_amount,
    format_amount,
    format_percent,
    parse_amount,
    percent_of,
    percent_rate,
    round_to_cents,
    sum_amounts,
    to_decimal,
    to_non_negative,
    to_positive,
)


class InvoicingError(ValueError):
    """Base class for every error this library raises on purpose."""

    code = "invoicing"


class UnknownProductError(InvoicingError, KeyError):
    """A catalog has no product with the requested SKU."""

    code = "unknown_product"

    def __str__(self) -> str:
        # KeyError quotes its message; show it plainly like other errors.
        return str(self.args[0]) if self.args else ""


class DuplicateProductError(InvoicingError):
    """A catalog already has a product with the same SKU."""

    code = "duplicate_product"


class UnknownJurisdictionError(InvoicingError):
    """The tax table has no rates for a customer's address."""

    code = "unknown_jurisdiction"


class CouponError(InvoicingError):
    """A coupon cannot be applied to a document."""

    code = "coupon"


class OrderError(InvoicingError):
    """An order cannot change as requested.

    Raised for edits to a confirmed order, status changes that are not
    allowed, orders that fail validation, and shipments of goods that were
    not ordered or are already shipped.
    """

    code = "order"


class CreditLimitError(InvoicingError):
    """An order is above the credit limit of its customer."""

    code = "credit_limit"


class CreditNoteError(InvoicingError):
    """A credit note cannot be built or credits more than the invoice allows."""

    code = "credit_note"


class SubscriptionError(InvoicingError):
    """A subscription cannot change as requested, or cannot be billed on a day."""

    code = "subscription"


class PaymentError(InvoicingError):
    """The ledger cannot record a document or a payment."""

    code = "payment"


class InvoiceError(InvoicingError):
    """An invoice cannot change as requested.

    Raised for edits to an invoice that is final or void, and for status
    changes that are not allowed.
    """

    code = "invoice"


# Every error class of the library, in the order of the hierarchy above.
ALL_ERRORS = (
    InvoicingError,
    UnknownProductError,
    DuplicateProductError,
    UnknownJurisdictionError,
    CouponError,
    OrderError,
    CreditLimitError,
    CreditNoteError,
    SubscriptionError,
    PaymentError,
    InvoiceError,
)


def error_codes() -> dict[str, type[InvoicingError]]:
    """Return every error code with its class, in the order of the hierarchy."""
    return {error.code: error for error in ALL_ERRORS}


def error_code(error: BaseException) -> str:
    """Return the code of an exception.

    Errors of the library give their own code. Any other ValueError gives
    "invalid_value", any TypeError "invalid_type", and everything else "unexpected".
    """
    if isinstance(error, InvoicingError):
        return error.code
    if isinstance(error, ValueError):
        return "invalid_value"
    if isinstance(error, TypeError):
        return "invalid_type"
    return "unexpected"


def describe_error(error: BaseException) -> str:
    """Return an exception as "code: message", for logs and for messages to people."""
    return f"{error_code(error)}: {error}"


class TaxCategory(Enum):
    """How a product is taxed.

    STANDARD and REDUCED use the rates of the customer's jurisdiction.
    ZERO is never taxed, whatever the jurisdiction.
    """

    STANDARD = "standard"
    REDUCED = "reduced"
    ZERO = "zero"

    @property
    def label(self) -> str:
        """The category as a capitalized word for documents: "Standard"."""
        return self.value.capitalize()

    @property
    def is_taxable(self) -> bool:
        """True for the categories that use the rates of a jurisdiction."""
        return self is not TaxCategory.ZERO


# What each category is for, in words that product managers use.
CATEGORY_DESCRIPTIONS = {
    TaxCategory.STANDARD: "Most goods and services.",
    TaxCategory.REDUCED: "Food, books, public transport and other goods that the law favors.",
    TaxCategory.ZERO: "Exports, some medical goods and other goods the law does not tax.",
}


def parse_category(text: str) -> TaxCategory:
    """Read a tax category from text. Case and spaces do not matter.

    Raises:
        ValueError: If the text names no category.
    """
    cleaned = text.strip().lower()
    for category in TaxCategory:
        if category.value == cleaned:
            return category
    names = ", ".join(category.value for category in TaxCategory)
    raise ValueError(f"unknown tax category {text.strip()!r}, expected one of {names}")


def describe_category(category: TaxCategory) -> str:
    """Return a sentence on what a category is for."""
    return CATEGORY_DESCRIPTIONS[category]


@dataclass(frozen=True)
class TaxRates:
    """Tax rates of one jurisdiction, as fractions: Decimal("0.19") is 19%."""

    standard: Decimal
    reduced: Decimal

    def __post_init__(self) -> None:
        for field in ("standard", "reduced"):
            rate = to_decimal(getattr(self, field), field)
            if not ZERO <= rate <= Decimal("1"):
                raise ValueError(f"{field} rate must be between 0 and 1, got {rate}")
            object.__setattr__(self, field, rate)

    @classmethod
    def from_percent(cls, standard: Decimal | int, reduced: Decimal | int) -> "TaxRates":
        """Make rates from percentages: from_percent(19, 7) is a standard rate of 0.19 and a reduced rate of 0.07."""
        return cls(to_decimal(standard, "standard") / HUNDRED, to_decimal(reduced, "reduced") / HUNDRED)

    @property
    def is_zero(self) -> bool:
        """True if neither rate charges any tax."""
        return self.standard == 0 and self.reduced == 0

    @property
    def spread(self) -> Decimal:
        """How far the reduced rate lies below the standard rate. Zero when the rates are equal."""
        return self.standard - self.reduced

    def with_standard(self, rate: Decimal) -> "TaxRates":
        """Return a copy with another standard rate."""
        return TaxRates(rate, self.reduced)

    def with_reduced(self, rate: Decimal) -> "TaxRates":
        """Return a copy with another reduced rate."""
        return TaxRates(self.standard, rate)

    def rate_for(self, category: TaxCategory) -> Decimal:
        """Return the rate that applies to goods of the given category."""
        if category is TaxCategory.STANDARD:
            return self.standard
        if category is TaxCategory.REDUCED:
            return self.reduced
        return ZERO

    def describe(self) -> str:
        """Return the rates as text: "standard 19%, reduced 7%"."""
        return f"standard {format_percent(self.standard)}, reduced {format_percent(self.reduced)}"

    def difference(self, other: "TaxRates") -> "TaxRates | None":
        """Return how the rates of other differ from these, as rates of the changes, or None when equal.

        Rates cannot be negative, so a rate that fell is shown as zero. Use
        it to tell people what a rate change will do.
        """
        if self == other:
            return None
        return TaxRates(max(other.standard - self.standard, ZERO), max(other.reduced - self.reduced, ZERO))


# Postal code pattern per country, applied to the code without spaces. Countries
# that are not listed accept any code of up to MAX_POSTAL_LENGTH characters.
_POSTAL_PATTERNS = {
    "DE": re.compile(r"\d{5}"),
    "FR": re.compile(r"\d{5}"),
    "NL": re.compile(r"\d{4}[A-Z]{2}"),
    "GB": re.compile(r"[A-Z]{1,2}\d[A-Z\d]?\d[A-Z]{2}"),
    "US": re.compile(r"\d{5}(-\d{4})?"),
    "CH": re.compile(r"\d{4}"),
}


MAX_POSTAL_LENGTH = 12


# Countries that write the region between the city and the postal code.
_REGION_BEFORE_POSTAL = {"US", "CA", "AU"}


@dataclass(frozen=True)
class Address:
    """Billing address.

    country is a two-letter country code such as "DE" or "US". region is an
    optional state or province code such as "CA". Both are stored in upper case.
    Tax rules need only country and region. street, city and postal_code are
    for the text on documents. A postal code is checked against the format of
    its country and stored in the usual form: "1012 AB" in the Netherlands and
    "SW1A 1AA" in Britain.
    """

    country: str
    region: str = ""
    street: str = ""
    city: str = ""
    postal_code: str = ""

    def __post_init__(self) -> None:
        country = self.country.strip().upper()
        if len(country) != 2 or not country.isalpha():
            raise ValueError(f"country must be a two-letter code, got {self.country!r}")
        object.__setattr__(self, "country", country)
        object.__setattr__(self, "region", self.region.strip().upper())
        object.__setattr__(self, "street", self.street.strip())
        object.__setattr__(self, "city", self.city.strip())
        object.__setattr__(self, "postal_code", _normalize_postal_code(country, self.postal_code))

    @property
    def code(self) -> str:
        """The country and region joined by a hyphen, such as "US-CA". Just the country without a region."""
        return f"{self.country}-{self.region}" if self.region else self.country

    def is_domestic(self, other: "Address") -> bool:
        """Return True if both addresses are in the same country."""
        return self.country == other.country

    def label(self, name: str) -> tuple[str, ...]:
        """Return the lines of a mailing label: the name, then the address lines, in upper case.

        Postal services read upper case best. Lines without content are left out.
        """
        return tuple(line.upper() for line in (name.strip(), *self.format_lines()) if line)

    def one_line(self) -> str:
        """Return the address as one line, the lines of format_lines joined by commas."""
        return ", ".join(self.format_lines())

    def format_lines(self) -> tuple[str, ...]:
        """Return the address as lines of text: street, postal line and country.

        Lines without content are left out. The postal line has the city and
        the postal code, in the order the country uses.
        """
        lines = [self.street, self._postal_line(), self.country]
        return tuple(line for line in lines if line)

    def _postal_line(self) -> str:
        if self.country in _REGION_BEFORE_POSTAL:
            parts = [self.city, self.region, self.postal_code]
        else:
            parts = [self.postal_code, self.city]
        return " ".join(part for part in parts if part)


def _normalize_postal_code(country: str, text: str) -> str:
    code = text.strip().upper()
    if not code:
        return ""
    compact = code.replace(" ", "")
    pattern = _POSTAL_PATTERNS.get(country)
    if pattern is None:
        if len(code) > MAX_POSTAL_LENGTH:
            raise ValueError(f"postal code is longer than {MAX_POSTAL_LENGTH} characters")
        return code
    if not pattern.fullmatch(compact):
        raise ValueError(f"{text!r} is not a postal code of {country}")
    if country == "NL":
        return f"{compact[:4]} {compact[4:]}"
    if country == "GB":
        return f"{compact[:-3]} {compact[-3:]}"
    return compact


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


_TRUE_TEXTS = {"1", "true", "yes", "y"}


@dataclass(frozen=True)
class RowError:
    """A row of an import that was left out. row counts from 1."""

    row: int
    message: str


@dataclass(frozen=True)
class ImportResult:
    """The customers an import built and the rows it left out."""

    registry: "CustomerRegistry"
    errors: tuple[RowError, ...]


class CustomerRegistry:
    """Customers by customer ID, in the order they were added."""

    def __init__(self, customers: Iterable[Customer] = ()) -> None:
        self._customers: dict[str, Customer] = {}
        for customer in customers:
            self.add(customer)

    @classmethod
    def from_rows(cls, rows: Iterable[Mapping[str, str]]) -> ImportResult:
        """Build a registry from rows of text fields, for example the lines of a CSV file.

        A row needs customer_id, name and country. It may have region, street,
        city, postal_code, tier, tax_exempt, credit_limit, email and vat_id.
        tax_exempt is true for "1", "true", "yes" and "y", in any case. A bad
        row does not stop the import. It is left out and reported with its
        row number.
        """
        registry = cls()
        errors = []
        for number, row in enumerate(rows, start=1):
            try:
                registry.add(_customer_from_row(row))
            except (ValueError, TypeError, InvoicingError) as error:
                errors.append(RowError(number, str(error)))
        return ImportResult(registry, tuple(errors))

    def add(self, customer: Customer) -> None:
        """Add a customer. Raise InvoicingError if the customer ID is taken."""
        if customer.customer_id in self._customers:
            raise InvoicingError(f"registry already has a customer with ID {customer.customer_id}")
        self._customers[customer.customer_id] = customer

    def replace(self, customer: Customer) -> None:
        """Swap in a changed customer. It keeps its place in the order.

        Raise InvoicingError if the registry has no customer with this ID.
        """
        self.get(customer.customer_id)
        self._customers[customer.customer_id] = customer

    def remove(self, customer_id: str) -> None:
        """Take a customer out. Raise InvoicingError if there is none with this ID."""
        self.get(customer_id)
        del self._customers[customer_id.strip()]

    def get(self, customer_id: str) -> Customer:
        """Return the customer with this ID. Raise InvoicingError if there is none."""
        try:
            return self._customers[customer_id.strip()]
        except KeyError:
            raise InvoicingError(f"no customer with ID {customer_id.strip()}") from None

    def find(self, name: str) -> tuple[Customer, ...]:
        """Return the customers whose name contains the text, ignoring case.

        The customers come back in the order they were added. Empty text
        matches every customer.
        """
        return self.search(name=name)

    def search(
        self,
        *,
        name: str = "",
        country: str = "",
        tier: CustomerTier | None = None,
    ) -> tuple[Customer, ...]:
        """Return the customers that match every filter given, in the order they were added.

        Args:
            name: Text the name contains, ignoring case.
            country: A country code, ignoring case.
            tier: A customer tier.
        """
        needle = name.strip().casefold()
        wanted_country = country.strip().upper()
        return tuple(
            customer
            for customer in self._customers.values()
            if needle in customer.name.casefold()
            and (not wanted_country or customer.address.country == wanted_country)
            and (tier is None or customer.tier is tier)
        )

    def tier_counts(self) -> dict[CustomerTier, int]:
        """Return how many customers each tier has. Tiers without customers count zero."""
        return {tier: sum(1 for customer in self if customer.tier is tier) for tier in CustomerTier}

    def customer_ids(self) -> tuple[str, ...]:
        """Return all customer IDs, sorted."""
        return tuple(sorted(self._customers))

    def find_duplicates(self) -> tuple[tuple[Customer, ...], ...]:
        """Return groups of customers that may be the same business, each group in the order added.

        Two customers are alike when they share an email address, a VAT ID,
        or a name that is the same after case, spaces and the company ending
        (Ltd, GmbH, Inc and similar) are ignored. Every group has at least two customers.
        """
        groups: dict[tuple[str, str], list[Customer]] = {}
        for customer in self._customers.values():
            keys = [("name", _name_key(customer.name))]
            if customer.email:
                keys.append(("email", customer.email))
            if customer.vat_id:
                keys.append(("vat", customer.vat_id))
            for key in keys:
                groups.setdefault(key, []).append(customer)
        found: list[tuple[Customer, ...]] = []
        for members in groups.values():
            group = tuple(members)
            if len(group) > 1 and group not in found:
                found.append(group)
        return tuple(found)

    def set_tiers(self, tiers: Mapping[str, CustomerTier]) -> dict[str, tuple[CustomerTier, CustomerTier]]:
        """Move customers to new tiers and return the changes as the old and the new tier per customer ID.

        tiers maps a customer ID to a tier. Customers already in their tier
        are left alone and not reported.

        Raises:
            InvoicingError: If a customer ID is not in the registry. Nothing is changed then.
        """
        for customer_id in tiers:
            self.get(customer_id)
        changed = {}
        for customer_id, tier in tiers.items():
            customer = self.get(customer_id)
            if customer.tier is not tier:
                changed[customer.customer_id] = (customer.tier, tier)
                self.replace(customer.with_tier(tier))
        return changed

    def anonymize(self, customer_id: str) -> Customer:
        """Replace a customer with its anonymized copy and return the copy. Raise InvoicingError if there is none."""
        customer = self.get(customer_id).anonymized()
        self.replace(customer)
        return customer

    def without_email(self) -> tuple[Customer, ...]:
        """Return the customers that have no email address, in the order they were added."""
        return tuple(customer for customer in self._customers.values() if not customer.email)

    def with_credit_limit_above(self, amount: Decimal) -> tuple[Customer, ...]:
        """Return the customers with an own credit limit above an amount, the highest limit first."""
        found = [customer for customer in self._customers.values() if customer.credit_limit is not None and customer.credit_limit > amount]
        return tuple(sorted(found, key=lambda customer: (-customer.credit_limit, customer.customer_id)))

    def countries(self) -> dict[str, int]:
        """Return how many customers live in each country, sorted by country code."""
        counts: dict[str, int] = {}
        for customer in self._customers.values():
            counts[customer.address.country] = counts.get(customer.address.country, 0) + 1
        return dict(sorted(counts.items()))

    def businesses(self) -> tuple[Customer, ...]:
        """Return the customers that have a VAT ID, in the order they were added."""
        return tuple(customer for customer in self._customers.values() if customer.is_business)

    def export_rows(self) -> list[dict[str, str]]:
        """Return the customers as rows of text fields, the form from_rows reads.

        from_rows(export_rows()) builds an equal registry. Empty fields are left out of the rows.
        """
        rows = []
        for customer in self._customers.values():
            fields = {
                "customer_id": customer.customer_id,
                "name": customer.name,
                "country": customer.address.country,
                "region": customer.address.region,
                "street": customer.address.street,
                "city": customer.address.city,
                "postal_code": customer.address.postal_code,
                "tier": customer.tier.value,
                "tax_exempt": "yes" if customer.tax_exempt else "",
                "credit_limit": "" if customer.credit_limit is None else str(customer.credit_limit),
                "email": customer.email,
                "vat_id": customer.vat_id,
            }
            rows.append({key: value for key, value in fields.items() if value})
        return rows

    def __contains__(self, customer_id: object) -> bool:
        return isinstance(customer_id, str) and customer_id.strip() in self._customers

    def __len__(self) -> int:
        return len(self._customers)

    def __iter__(self) -> Iterator[Customer]:
        return iter(self._customers.values())


def _customer_from_row(row: Mapping[str, str]) -> Customer:
    customer_id = _required(row, "customer_id")
    name = _required(row, "name")
    country = _required(row, "country")
    address = Address(
        country,
        row.get("region", ""),
        row.get("street", ""),
        row.get("city", ""),
        row.get("postal_code", ""),
    )
    return Customer(
        customer_id,
        name,
        address,
        _tier_from_text(row.get("tier", "")),
        row.get("tax_exempt", "").strip().lower() in _TRUE_TEXTS,
        _limit_from_text(row.get("credit_limit", "")),
        row.get("email", ""),
        row.get("vat_id", ""),
    )


def _required(row: Mapping[str, str], field: str) -> str:
    value = row.get(field, "").strip()
    if not value:
        raise ValueError(f"{field} is required")
    return value


def _tier_from_text(text: str) -> CustomerTier:
    if not text.strip():
        return CustomerTier.STANDARD
    try:
        return CustomerTier(text.strip().lower())
    except ValueError:
        raise ValueError(f"unknown tier {text.strip()!r}") from None


def _limit_from_text(text: str) -> Decimal | None:
    if not text.strip():
        return None
    try:
        return parse_amount(text)
    except ValueError:
        raise ValueError(f"credit_limit is not an amount: {text.strip()!r}") from None


# Endings of company names that do not tell two companies apart.
_COMPANY_ENDINGS = {"ltd", "limited", "gmbh", "ag", "inc", "llc", "sa", "sarl", "bv", "nv", "co", "corp", "plc"}


def _name_key(name: str) -> str:
    words = [word.strip(".,").casefold() for word in name.split()]
    return " ".join(word for word in words if word and word not in _COMPANY_ENDINGS)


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


def normalize_sku(sku: str) -> str:
    """Return the SKU as stored: trimmed and in upper case.

    Every lookup and every comparison of SKUs goes through this function, so
    one rule decides when two codes mean the same product.
    """
    return sku.strip().upper()


def sku_prefix(sku: str) -> str:
    """Return the part of a SKU before its first hyphen, as the product family.

    "NB-01" belongs to the family "NB". A SKU without a hyphen is its own family.
    """
    return normalize_sku(sku).split("-", 1)[0]


def sku_suffix(sku: str) -> str:
    """Return the part of a SKU after its first hyphen, or an empty text when it has no hyphen."""
    normalized = normalize_sku(sku)
    return normalized.split("-", 1)[1] if "-" in normalized else ""


def next_sku(prefix: str, existing: Iterable[str], width: int = 2) -> str:
    """Return the next free SKU of a family: one more than the highest number the family has.

    SKUs of the family are those of the form PREFIX-NUMBER. Others, such as
    "NB-A5", do not count. The first SKU of a family ends in 01.

    Raises:
        ValueError: If the prefix is empty or has a hyphen.
    """
    family = normalize_sku(prefix).rstrip("-")
    if not family or "-" in family:
        raise ValueError(f"a family prefix must be one word, got {prefix!r}")
    highest = 0
    for sku in existing:
        suffix = sku_suffix(sku)
        if sku_prefix(sku) == family and suffix.isdigit():
            highest = max(highest, int(suffix))
    return f"{family}-{highest + 1:0{width}d}"


def group_by_family(skus: Iterable[str]) -> dict[str, list[str]]:
    """Group SKUs by family. Families and the SKUs inside them are in the order of first appearance, normalized."""
    families: dict[str, list[str]] = {}
    for sku in skus:
        normalized = normalize_sku(sku)
        families.setdefault(sku_prefix(normalized), []).append(normalized)
    return families


def ean13_check_digit(first_twelve: str) -> int:
    """Return the check digit for the first twelve digits of an EAN-13 barcode.

    The digits are weighted 1 and 3 from the left. The check digit brings
    their sum up to a multiple of ten.

    Raises:
        ValueError: If the text is not twelve digits.
    """
    if len(first_twelve) != 12 or not first_twelve.isascii() or not first_twelve.isdigit():
        raise ValueError(f"expected twelve digits, got {first_twelve!r}")
    total = sum(int(digit) * (3 if index % 2 else 1) for index, digit in enumerate(first_twelve))
    return (10 - total % 10) % 10


def is_valid_ean13(code: str) -> bool:
    """Return True if the text is thirteen digits whose last digit is the right check digit. Spaces are ignored."""
    digits = "".join(code.split())
    return len(digits) == 13 and digits.isascii() and digits.isdigit() and ean13_check_digit(digits[:12]) == int(digits[12])


def suggest_sku(name: str, existing: Iterable[str], width: int = 2) -> str:
    """Suggest a SKU for a new product from its name, such as "NB-03" for "Notebook A5".

    The family is the first two letters of the first word of the name, in
    upper case, or the whole word when it is shorter. The number follows the
    highest number the family already has, as next_sku works it out.

    Raises:
        ValueError: If the name has no letters.
    """
    letters = [word for word in "".join(char if char.isalpha() else " " for char in name).split()]
    if not letters:
        raise ValueError(f"cannot make a SKU from the name {name!r}")
    return next_sku(letters[0][:2].upper(), existing, width)


@dataclass(frozen=True)
class Product:
    """Something the business sells, with its list price.

    The SKU is stored in upper case, so lookups ignore case.

    weight_grams is the weight of one unit, used for shipping. Zero means the
    weight is not known. A product that is not active is no longer sold.
    Orders take at least min_order_quantity units, and a multiple of
    order_multiple units, such as boxes of six. cost_price is what one unit
    costs the business. It is None when the cost is not known.
    """

    sku: str
    name: str
    unit_price: Decimal
    tax_category: TaxCategory = TaxCategory.STANDARD
    description: str = ""
    weight_grams: int = 0
    active: bool = True
    min_order_quantity: int = 1
    order_multiple: int = 1
    cost_price: Decimal | None = None
    barcode: str = ""

    def __post_init__(self) -> None:
        sku = normalize_sku(self.sku)
        name = self.name.strip()
        unit_price = to_non_negative(self.unit_price, "unit_price")
        if not sku:
            raise ValueError("sku must not be empty")
        if not name:
            raise ValueError("name must not be empty")
        _require_whole(self.weight_grams, "weight_grams", minimum=0)
        _require_whole(self.min_order_quantity, "min_order_quantity", minimum=1)
        _require_whole(self.order_multiple, "order_multiple", minimum=1)
        object.__setattr__(self, "sku", sku)
        object.__setattr__(self, "name", name)
        object.__setattr__(self, "unit_price", unit_price)
        object.__setattr__(self, "description", self.description.strip())
        if self.cost_price is not None:
            object.__setattr__(self, "cost_price", to_non_negative(self.cost_price, "cost_price"))
        barcode = "".join(self.barcode.split())
        if barcode and not is_valid_ean13(barcode):
            raise ValueError(f"not a valid EAN-13 barcode: {self.barcode!r}")
        object.__setattr__(self, "barcode", barcode)

    def label(self) -> str:
        """Return the product as one line for lists: "NB-01 Notebook 2.50". A product that is not sold shows "(discontinued)"."""
        text = f"{self.sku} {self.name} {self.unit_price}"
        return text if self.active else f"{text} (discontinued)"

    def with_weight(self, weight_grams: int) -> "Product":
        """Return a copy of the product with another unit weight."""
        return dataclasses.replace(self, weight_grams=weight_grams)

    def with_order_rules(self, min_order_quantity: int = 1, order_multiple: int = 1) -> "Product":
        """Return a copy with other quantity rules for orders."""
        return dataclasses.replace(self, min_order_quantity=min_order_quantity, order_multiple=order_multiple)

    def allowed_quantities(self, limit: int) -> tuple[int, ...]:
        """Return the quantities up to limit that an order may hold: from the minimum, in steps of the order multiple."""
        return tuple(quantity for quantity in range(self.min_order_quantity, limit + 1) if quantity % self.order_multiple == 0)

    def with_price(self, unit_price: Decimal) -> "Product":
        """Return a copy of the product with another list price."""
        return dataclasses.replace(self, unit_price=unit_price)

    @property
    def margin(self) -> Decimal | None:
        """The profit on one unit at list price: the price less the cost. None when the cost is not known."""
        if self.cost_price is None:
            return None
        return self.unit_price - self.cost_price

    @property
    def margin_percent(self) -> Decimal | None:
        """The margin as a percentage of the list price, to two decimals.

        None when the cost is not known or the price is zero.
        """
        if self.margin is None or self.unit_price == 0:
            return None
        return percent_rate(self.margin, self.unit_price) if self.margin >= 0 else -percent_rate(-self.margin, self.unit_price)

    def price_for_margin(self, margin_percent: Decimal) -> Decimal:
        """Return the list price that gives a margin in percent over the cost, rounded to cents.

        Raises:
            ValueError: If the cost is not known or the margin is not below 100 percent.
        """
        if self.cost_price is None:
            raise ValueError(f"product {self.sku} has no cost price")
        if margin_percent >= 100:
            raise ValueError("the margin must be below 100 percent")
        return round_to_cents(self.cost_price / (1 - margin_percent / HUNDRED))

    @property
    def weight_kilograms(self) -> Decimal:
        """The weight of one unit in kilograms, to three decimals."""
        return (Decimal(self.weight_grams) / 1000).quantize(Decimal("0.001"))

    def discontinued(self) -> "Product":
        """Return a copy of the product that is no longer sold."""
        return dataclasses.replace(self, active=False)

    def quantity_problem(self, quantity: int) -> str | None:
        """Return why a quantity cannot be ordered, or None when it can.

        The quantity must reach the minimum order quantity and be a multiple
        of the order multiple.
        """
        if quantity < self.min_order_quantity:
            return f"{self.sku} needs at least {self.min_order_quantity} units, got {quantity}"
        if quantity % self.order_multiple:
            return f"{self.sku} is sold in multiples of {self.order_multiple}, got {quantity}"
        return None


def _require_whole(value: object, field: str, minimum: int) -> None:
    if isinstance(value, bool) or not isinstance(value, int):
        raise TypeError(f"{field} must be a whole number")
    if value < minimum:
        raise ValueError(f"{field} must be at least {minimum}")


@dataclass(frozen=True)
class PriceChange:
    """A new list price that takes effect on a day."""

    sku: str
    unit_price: Decimal
    effective_from: date


@dataclass(frozen=True)
class CatalogRowError:
    """A row of a catalog import that was left out. row counts from 1."""

    row: int
    message: str


@dataclass(frozen=True)
class CatalogImport:
    """The catalog an import built and the rows it left out."""

    catalog: "Catalog"
    errors: tuple[CatalogRowError, ...]


class Catalog:
    """Products by SKU, in the order they were added.

    A bundle is a product too: after add_bundle, get(bundle.sku) returns the
    bundle as a product, and bundle(bundle.sku) returns the bundle itself.

    The list price of a product can change on a later day. get(sku, on=day)
    returns the product with the price of that day.
    """

    def __init__(self, products: Iterable[Product] = ()) -> None:
        self._products: dict[str, Product] = {}
        self._bundles: dict[str, Bundle] = {}
        self._price_changes: dict[str, list[PriceChange]] = {}
        for product in products:
            self.add(product)

    @classmethod
    def from_rows(cls, rows: Iterable[Mapping[str, str]]) -> "CatalogImport":
        """Build a catalog from rows of text fields, for example the lines of a CSV file.

        A row needs sku, name and unit_price. It may have tax_category,
        description, weight_grams, min_order_quantity, order_multiple and
        cost_price. A bad row does not stop the import. It is left out and
        reported with its row number.
        """
        catalog = cls()
        errors = []
        for number, row in enumerate(rows, start=1):
            try:
                catalog.add(_product_from_row(row))
            except (ValueError, TypeError, InvoicingError) as error:
                errors.append(CatalogRowError(number, str(error)))
        return CatalogImport(catalog, tuple(errors))

    def export_rows(self) -> list[dict[str, str]]:
        """Return the products as rows of text fields, the form from_rows reads. Empty and default fields are left out."""
        rows = []
        for product in self._products.values():
            fields = {
                "sku": product.sku,
                "name": product.name,
                "unit_price": str(product.unit_price),
                "tax_category": product.tax_category.value if product.tax_category is not TaxCategory.STANDARD else "",
                "description": product.description,
                "weight_grams": str(product.weight_grams) if product.weight_grams else "",
                "min_order_quantity": str(product.min_order_quantity) if product.min_order_quantity != 1 else "",
                "order_multiple": str(product.order_multiple) if product.order_multiple != 1 else "",
                "cost_price": "" if product.cost_price is None else str(product.cost_price),
                "barcode": product.barcode,
            }
            rows.append({key: value for key, value in fields.items() if value})
        return rows

    def add(self, product: Product) -> None:
        """Add a product. Raise DuplicateProductError if the SKU is taken."""
        if product.sku in self._products:
            raise DuplicateProductError(f"catalog already has a product with SKU {product.sku}")
        self._products[product.sku] = product

    def add_bundle(self, bundle: Bundle) -> None:
        """Add a bundle as a product.

        Raise UnknownProductError if a component is not in the catalog and
        DuplicateProductError if the SKU of the bundle is taken.
        """
        for sku in bundle.component_skus:
            self.get(sku)
        self.add(bundle.as_product())
        self._bundles[bundle.sku] = bundle

    def get(self, sku: str, on: date | None = None) -> Product:
        """Return the product with this SKU, or raise UnknownProductError.

        With a day, the product has the list price that was in force that day.
        """
        try:
            product = self._products[normalize_sku(sku)]
        except KeyError:
            raise UnknownProductError(f"no product with SKU {sku.strip()}") from None
        if on is None:
            return product
        return product.with_price(self._price_on(product, on))

    def bundle(self, sku: str) -> Bundle:
        """Return the bundle with this SKU, or raise UnknownProductError."""
        try:
            return self._bundles[normalize_sku(sku)]
        except KeyError:
            raise UnknownProductError(f"no bundle with SKU {sku.strip()}") from None

    def remove(self, sku: str) -> None:
        """Take a product out of the catalog.

        Raise UnknownProductError if there is no such product. A bundle that
        uses the product stays: remove the bundle first.
        """
        product = self.get(sku)
        using = [bundle.sku for bundle in self._bundles.values() if product.sku in bundle.component_skus]
        if using:
            raise DuplicateProductError(f"{product.sku} is a component of bundle {using[0]}")
        del self._products[product.sku]
        self._bundles.pop(product.sku, None)
        self._price_changes.pop(product.sku, None)

    def discontinue(self, sku: str) -> None:
        """Mark a product as no longer sold. It stays in the catalog."""
        product = self.get(sku)
        self._products[product.sku] = product.discontinued()

    def schedule_price(self, sku: str, unit_price: Decimal, effective_from: date) -> PriceChange:
        """Set the list price of a product from a day on and return the change.

        Raise UnknownProductError if there is no such product. A second change
        for the same day replaces the first.
        """
        product = self.get(sku)
        change = PriceChange(product.sku, to_non_negative(unit_price, "unit_price"), effective_from)
        history = [item for item in self._price_changes.get(product.sku, []) if item.effective_from != effective_from]
        self._price_changes[product.sku] = sorted([*history, change], key=lambda item: item.effective_from)
        return change

    def price_history(self, sku: str) -> tuple[PriceChange, ...]:
        """Return the scheduled price changes of a product, earliest first."""
        return tuple(self._price_changes.get(self.get(sku).sku, ()))

    def search(self, text: str) -> tuple[Product, ...]:
        """Return the products whose SKU or name contains the text, ignoring case, in catalog order."""
        needle = text.strip().casefold()
        return tuple(
            product
            for product in self._products.values()
            if needle in product.sku.casefold() or needle in product.name.casefold()
        )

    def by_barcode(self, barcode: str) -> Product:
        """Return the product with this EAN-13 barcode, spaces ignored, or raise UnknownProductError."""
        wanted = "".join(barcode.split())
        for product in self._products.values():
            if wanted and product.barcode == wanted:
                return product
        raise UnknownProductError(f"no product with barcode {wanted}")

    def substitutes(self, sku: str, tolerance_percent: Decimal = Decimal("25")) -> tuple[Product, ...]:
        """Return the products that could replace a product that is out of stock, the closest price first.

        A substitute is another product that is still sold, in the same tax
        category and the same SKU family, with a list price within the
        tolerance of the price of the product.

        Raises:
            UnknownProductError: If there is no product with the SKU.
        """
        original = self.get(sku)
        margin = original.unit_price * tolerance_percent / 100
        found = [
            product
            for product in self.family(original.sku)
            if product.sku != original.sku
            and product.active
            and product.tax_category is original.tax_category
            and abs(product.unit_price - original.unit_price) <= margin
        ]
        return tuple(sorted(found, key=lambda product: (abs(product.unit_price - original.unit_price), product.sku)))

    def in_category(self, category: TaxCategory) -> tuple[Product, ...]:
        """Return the products of one tax category, in catalog order."""
        return tuple(product for product in self._products.values() if product.tax_category is category)

    def family(self, prefix: str) -> tuple[Product, ...]:
        """Return the products whose SKU starts with the prefix and a hyphen, such as NB for NB-01."""
        wanted = sku_prefix(prefix)
        return tuple(product for product in self._products.values() if sku_prefix(product.sku) == wanted)

    def price_range(self) -> tuple[Decimal, Decimal] | None:
        """Return the lowest and the highest list price of the products that are still sold, or None without any."""
        prices = [product.unit_price for product in self.active_products]
        return (min(prices), max(prices)) if prices else None

    def average_price(self, category: TaxCategory | None = None) -> Decimal | None:
        """Return the average list price of the products still sold, rounded to cents, or None without any.

        With a category, only the products of that tax category count.
        """
        prices = [
            product.unit_price for product in self.active_products if category is None or product.tax_category is category
        ]
        return average_amount(prices) if prices else None

    def category_counts(self) -> dict[TaxCategory, int]:
        """Return how many products each tax category has. Categories without products count zero."""
        return {category: len(self.in_category(category)) for category in TaxCategory}

    def missing_costs(self) -> tuple[Product, ...]:
        """Return the products that have no cost price, in catalog order. Margin reports skip them."""
        return tuple(product for product in self._products.values() if product.cost_price is None)

    def low_margin(self, below_percent: Decimal) -> tuple[Product, ...]:
        """Return the products whose margin is below a percentage of the price, the lowest margin first.

        Products without a cost price, or a price of zero, are left out.
        """
        found = [
            product
            for product in self._products.values()
            if product.margin_percent is not None and product.margin_percent < below_percent
        ]
        return tuple(sorted(found, key=lambda product: (product.margin_percent, product.sku)))

    @property
    def products(self) -> tuple[Product, ...]:
        return tuple(self._products.values())

    @property
    def active_products(self) -> tuple[Product, ...]:
        """The products that are still sold."""
        return tuple(product for product in self._products.values() if product.active)

    @property
    def bundles(self) -> tuple[Bundle, ...]:
        return tuple(self._bundles.values())

    def __contains__(self, sku: object) -> bool:
        return isinstance(sku, str) and normalize_sku(sku) in self._products

    def __len__(self) -> int:
        return len(self._products)

    def _price_on(self, product: Product, on: date) -> Decimal:
        price = product.unit_price
        for change in self._price_changes.get(product.sku, ()):
            if change.effective_from <= on:
                price = change.unit_price
        return price


class Stock:
    """How many units of each SKU the warehouse holds, and how many of them are promised.

    A unit is on hand, or reserved for an order, or available: available is
    on hand less reserved. Receiving goods adds to what is on hand. Reserving
    sets units aside without taking them out. Shipping takes reserved units
    out of the warehouse.
    """

    def __init__(self, on_hand: Mapping[str, int] | None = None, reorder_levels: Mapping[str, int] | None = None) -> None:
        self._on_hand: dict[str, int] = {}
        self._reserved: dict[str, int] = {}
        self._reorder_levels = {normalize_sku(sku): level for sku, level in (reorder_levels or {}).items()}
        for sku, quantity in (on_hand or {}).items():
            self.receive(sku, quantity)

    def receive(self, sku: str, quantity: int) -> None:
        """Add delivered units to what is on hand. Raise ValueError unless quantity is a positive whole number."""
        _require_units(quantity)
        key = normalize_sku(sku)
        self._on_hand[key] = self._on_hand.get(key, 0) + quantity

    def on_hand(self, sku: str) -> int:
        return self._on_hand.get(normalize_sku(sku), 0)

    def reserved(self, sku: str) -> int:
        return self._reserved.get(normalize_sku(sku), 0)

    def available(self, sku: str) -> int:
        """Units that are on hand and not reserved."""
        return self.on_hand(sku) - self.reserved(sku)

    def reserve(self, sku: str, quantity: int) -> None:
        """Set units aside for an order.

        Raise ValueError unless quantity is a positive whole number, and
        InvoicingError if fewer units are available.
        """
        _require_units(quantity)
        if quantity > self.available(sku):
            raise InvoicingError(f"cannot reserve {quantity} of {normalize_sku(sku)}, only {self.available(sku)} available")
        key = normalize_sku(sku)
        self._reserved[key] = self._reserved.get(key, 0) + quantity

    def release(self, sku: str, quantity: int) -> None:
        """Give reserved units back, for example when an order is cancelled. Raise InvoicingError if fewer are reserved."""
        _require_units(quantity)
        if quantity > self.reserved(sku):
            raise InvoicingError(f"cannot release {quantity} of {normalize_sku(sku)}, only {self.reserved(sku)} reserved")
        self._reserved[normalize_sku(sku)] -= quantity

    def ship(self, sku: str, quantity: int) -> None:
        """Take shipped units out of the warehouse. They must have been reserved. Raise InvoicingError otherwise."""
        self.release(sku, quantity)
        self._on_hand[normalize_sku(sku)] -= quantity

    def take(self, sku: str, quantity: int) -> None:
        """Take available units out of the warehouse at once, without reserving them first.

        Raise InvoicingError if fewer units are available.
        """
        _require_units(quantity)
        if quantity > self.available(sku):
            raise InvoicingError(f"cannot take {quantity} of {normalize_sku(sku)}, only {self.available(sku)} available")
        self._on_hand[normalize_sku(sku)] -= quantity

    def available_units(self) -> dict[str, int]:
        """Return the available units per SKU, sorted by SKU. SKUs without available units are left out."""
        return {sku: self.available(sku) for sku in sorted(self._on_hand) if self.available(sku) > 0}

    def low_stock(self) -> dict[str, int]:
        """Return the SKUs whose available units are at or below their reorder level, with the units available.

        SKUs without a reorder level never show up here.
        """
        return {
            sku: self.available(sku)
            for sku, level in sorted(self._reorder_levels.items())
            if self.available(sku) <= level
        }

    def reorder_quantities(self, target: Mapping[str, int]) -> dict[str, int]:
        """Return how many units to order to bring the low SKUs up to a target level.

        target maps a SKU to the units to hold. Only the SKUs in low_stock
        are ordered. A SKU without a target is left out.
        """
        wanted = {normalize_sku(sku): level for sku, level in target.items()}
        return {sku: wanted[sku] - available for sku, available in self.low_stock().items() if wanted.get(sku, 0) > available}


def _require_units(quantity: int) -> None:
    if isinstance(quantity, bool) or not isinstance(quantity, int):
        raise TypeError("quantity must be a whole number")
    if quantity <= 0:
        raise ValueError("quantity must be positive")


def _product_from_row(row: Mapping[str, str]) -> Product:
    for field in ("sku", "name", "unit_price"):
        if not row.get(field, "").strip():
            raise ValueError(f"{field} is required")
    try:
        price = parse_amount(row["unit_price"])
        cost = parse_amount(row["cost_price"]) if row.get("cost_price", "").strip() else None
    except ValueError as error:
        raise ValueError(f"price: {error}") from None
    return Product(
        row["sku"],
        row["name"],
        price,
        parse_category(row.get("tax_category", "") or "standard"),
        row.get("description", ""),
        _whole(row, "weight_grams", 0),
        True,
        _whole(row, "min_order_quantity", 1),
        _whole(row, "order_multiple", 1),
        cost,
        row.get("barcode", ""),
    )


def _whole(row: Mapping[str, str], field: str, default: int) -> int:
    text = row.get(field, "").strip()
    if not text:
        return default
    if not text.isdigit():
        raise ValueError(f"{field} must be a whole number, got {text!r}")
    return int(text)


@dataclass(frozen=True)
class Bundle:
    """A set of products that customers buy as one item at one price.

    components is a sequence of (product, quantity) pairs. The bundle has its
    own SKU and its own unit price. It is usually cheaper than buying the
    components one by one.
    """

    sku: str
    name: str
    components: Sequence[tuple[Product, int]]
    unit_price: Decimal

    def __post_init__(self) -> None:
        components = tuple((product, quantity) for product, quantity in self.components)
        if not components:
            raise ValueError("a bundle needs at least one component")
        for product, quantity in components:
            if isinstance(quantity, bool) or not isinstance(quantity, int):
                raise TypeError(f"quantity of {product.sku} must be a whole number")
            if quantity <= 0:
                raise ValueError(f"quantity of {product.sku} must be positive")
        skus = [product.sku for product, _ in components]
        if len(set(skus)) != len(skus):
            raise ValueError("a bundle lists each component once")
        # Build the product first: it validates and normalizes sku, name and price.
        product = Product(self.sku, self.name, self.unit_price, _shared_tax_category(components))
        object.__setattr__(self, "sku", product.sku)
        object.__setattr__(self, "name", product.name)
        object.__setattr__(self, "unit_price", product.unit_price)
        object.__setattr__(self, "components", components)

    @property
    def component_skus(self) -> tuple[str, ...]:
        """The SKUs of the components, in the order given."""
        return tuple(product.sku for product, _ in self.components)

    @property
    def components_price(self) -> Decimal:
        """What the components cost when bought one by one at list price."""
        return sum_amounts(round_to_cents(product.unit_price * quantity) for product, quantity in self.components)

    @property
    def savings(self) -> Decimal:
        """How much a customer saves against buying the components one by one.

        The result is zero when the bundle costs as much as its components or more.
        """
        return max(self.components_price - self.unit_price, ZERO)

    @property
    def discount_percent(self) -> Decimal:
        """The savings as a percentage of the component price, rounded to two decimals.

        A bundle that saves nothing has a discount of zero.
        """
        if self.components_price == 0:
            return ZERO
        return percent_rate(self.savings, self.components_price)

    def expand(self, quantity: int = 1) -> dict[str, int]:
        """Return the units of each component SKU in a number of bundles.

        Warehouses pick components, not bundles.
        """
        return {product.sku: component_quantity * quantity for product, component_quantity in self.components}

    def component_allocation(self) -> dict[str, Decimal]:
        """Return how the bundle price is shared over its components, per bundle.

        The bundle price is split in proportion to the list price of each
        component line, in whole cents. Credit notes use it to credit a single
        component. The shares add up to the bundle price.
        """
        weights = [round_to_cents(product.unit_price * quantity) for product, quantity in self.components]
        if not any(weights):
            weights = [quantity for _, quantity in self.components]
        shares = allocate_amount(self.unit_price, weights)
        return dict(zip(self.component_skus, shares))

    def units_available(self, available: Mapping[str, int]) -> int:
        """Return how many whole bundles can be made from the units available.

        Args:
            available: Units available per component SKU. A missing SKU has none.
        """
        return min(available.get(product.sku, 0) // quantity for product, quantity in self.components)

    def limiting_component(self, available: Mapping[str, int]) -> str:
        """Return the SKU of the component that runs out first, the one that limits units_available.

        On a tie the component that is listed first wins.
        """
        return min(self.components, key=lambda pair: available.get(pair[0].sku, 0) // pair[1])[0].sku

    @property
    def cost_price(self) -> Decimal | None:
        """What the components cost together, or None when the cost of a component is not known."""
        costs = [product.cost_price for product, _ in self.components]
        if any(cost is None for cost in costs):
            return None
        return sum_amounts(round_to_cents(cost * quantity) for cost, (_, quantity) in zip(costs, self.components))

    @classmethod
    def with_discount(cls, sku: str, name: str, components: Sequence[tuple[Product, int]], discount_percent: Decimal) -> "Bundle":
        """Make a bundle that is a percentage cheaper than its components bought one by one.

        Raises:
            ValueError: If the discount is not from 0 up to 100.
        """
        if not ZERO <= discount_percent <= 100:
            raise ValueError("discount_percent must be between 0 and 100")
        list_price = sum_amounts(round_to_cents(product.unit_price * quantity) for product, quantity in components)
        return cls(sku, name, components, list_price - percent_of(list_price, discount_percent))

    def contains(self, sku: str) -> bool:
        """Return True if the SKU is a component of the bundle."""
        return normalize_sku(sku) in self.component_skus

    def quantity_of(self, sku: str) -> int:
        """Return how many units of a component one bundle holds. Zero for a SKU that is not a component."""
        key = normalize_sku(sku)
        return next((quantity for product, quantity in self.components if product.sku == key), 0)

    def substitute(self, sku: str, replacement: Product) -> "Bundle":
        """Return a copy of the bundle where one component is swapped for another product, in the same place and quantity.

        The price does not change.

        Raises:
            ValueError: If the SKU is not a component, or the replacement is a component already.
        """
        key = normalize_sku(sku)
        if not self.contains(key):
            raise ValueError(f"{key} is not a component of bundle {self.sku}")
        if replacement.sku != key and self.contains(replacement.sku):
            raise ValueError(f"{replacement.sku} is a component of bundle {self.sku} already")
        swapped = [(replacement, quantity) if product.sku == key else (product, quantity) for product, quantity in self.components]
        return Bundle(self.sku, self.name, swapped, self.unit_price)

    def scaled(self, factor: int, sku: str, name: str) -> "Bundle":
        """Return a bundle that holds factor times the units of every component, at factor times the price.

        Use it for a double pack of a bundle. The new bundle needs its own SKU and name.

        Raises:
            ValueError: If factor is below two.
        """
        if factor < 2:
            raise ValueError("factor must be at least 2")
        return Bundle(sku, name, [(product, quantity * factor) for product, quantity in self.components], self.unit_price * factor)

    def pricing_warnings(self) -> tuple[str, ...]:
        """Return what looks wrong with the price of the bundle, or an empty tuple.

        A bundle that costs more than its components bought one by one has no
        point. A bundle that costs less than its components cost the business
        loses money on every sale.
        """
        warnings = []
        if self.unit_price > self.components_price:
            warnings.append(f"bundle {self.sku} costs more than its components together")
        cost = self.cost_price
        if cost is not None and self.unit_price < cost:
            warnings.append(f"bundle {self.sku} is priced below the cost of its components")
        return tuple(warnings)

    def as_product(self) -> Product:
        """Return the bundle as a product that goes on invoice and order lines."""
        return Product(self.sku, self.name, self.unit_price, _shared_tax_category(self.components), cost_price=self.cost_price)


def _shared_tax_category(components: Sequence[tuple[Product, int]]) -> TaxCategory:
    """The tax category of the bundle: the one its components share, else standard."""
    categories = {product.tax_category for product, _ in components}
    return categories.pop() if len(categories) == 1 else TaxCategory.STANDARD


@dataclass(frozen=True)
class PriceQuote:
    """What a customer pays for a quantity of a product, and why."""

    sku: str
    quantity: int
    list_price: Decimal
    unit_price: Decimal
    reason: str

    @property
    def total(self) -> Decimal:
        """The price of all units, rounded to cents."""
        return round_to_cents(self.unit_price * self.quantity)

    @property
    def saving(self) -> Decimal:
        """What all units cost less than at list price."""
        return round_to_cents(self.list_price * self.quantity) - self.total


class PriceList:
    """Contract prices by SKU, agreed with one customer.

    A contract price only ever lowers the price: when it is above the list
    price, the list price applies.

    A price list can be valid for a time only: valid_from and valid_until are
    the first and the last day, and either may be left out. Outside that time
    the list prices apply.

    A SKU can also have quantity breaks: from a number of units on, a lower
    contract price applies. breaks maps a SKU to pairs of the smallest
    quantity and the price from there on. The base contract price applies
    below the first break.
    """

    def __init__(
        self,
        prices_by_sku: Mapping[str, Decimal] | None = None,
        *,
        valid_from: date | None = None,
        valid_until: date | None = None,
        breaks: Mapping[str, Sequence[tuple[int, Decimal]]] | None = None,
    ) -> None:
        if valid_from is not None and valid_until is not None and valid_until < valid_from:
            raise ValueError("price list ends before it starts")
        self._valid_from = valid_from
        self._valid_until = valid_until
        self._prices: dict[str, Decimal] = {}
        for sku, price in (prices_by_sku or {}).items():
            price = to_non_negative(price, f"price of {sku}")
            normalized_sku = normalize_sku(sku)
            if normalized_sku in self._prices:
                raise ValueError(f"price list has two prices for SKU {normalized_sku}")
            self._prices[normalized_sku] = price
        self._breaks = {normalize_sku(sku): _clean_breaks(sku, pairs) for sku, pairs in (breaks or {}).items()}

    @classmethod
    def percent_off(cls, products: Sequence[Product], percent: Decimal, **validity: date | None) -> "PriceList":
        """Make a price list that gives a percentage off the list price of the given products.

        Args:
            products: The products the contract covers.
            percent: The percentage off, from 0 up to 100.
            **validity: valid_from and valid_until, as in the constructor.

        Raises:
            ValueError: If percent is outside 0 to 100.
        """
        if not ZERO <= percent <= 100:
            raise ValueError("percent must be between 0 and 100")
        prices = {product.sku: product.unit_price - percent_of(product.unit_price, percent) for product in products}
        return cls(prices, **validity)

    def is_valid_on(self, day: date) -> bool:
        """Return True if the price list is in force on a day."""
        return (self._valid_from is None or day >= self._valid_from) and (
            self._valid_until is None or day <= self._valid_until
        )

    def price_for(self, product: Product, quantity: int = 1, on: date | None = None) -> Decimal:
        """Return the unit price this customer pays for the product.

        Args:
            product: The product to price.
            quantity: The units bought. Quantity breaks use it.
            on: The day of the purchase. None skips the validity check.
        """
        if on is not None and not self.is_valid_on(on):
            return product.unit_price
        contract_price = self._contract_price(product.sku, quantity)
        if contract_price is None:
            return product.unit_price
        return min(contract_price, product.unit_price)

    def quote(self, product: Product, quantity: int = 1, on: date | None = None) -> "PriceQuote":
        """Return the price of a product for a quantity on a day, with where it comes from.

        The reason is "list price" when this list has no price for the SKU,
        "list price (outside validity)" when the list is not valid on the day,
        "list price (contract price is higher)" when the contract price is
        not lower, "quantity break" when a break set the price, and
        "contract price" otherwise.
        """
        list_price = product.unit_price
        if on is not None and not self.is_valid_on(on):
            return PriceQuote(product.sku, quantity, list_price, list_price, "list price (outside validity)")
        contract = self._contract_price(product.sku, quantity)
        if contract is None:
            return PriceQuote(product.sku, quantity, list_price, list_price, "list price")
        if contract >= list_price:
            return PriceQuote(product.sku, quantity, list_price, list_price, "list price (contract price is higher)")
        broken = any(quantity >= minimum for minimum, _ in self._breaks.get(product.sku, ()))
        return PriceQuote(product.sku, quantity, list_price, contract, "quantity break" if broken else "contract price")

    def saving_for(self, product: Product, quantity: int = 1, on: date | None = None) -> Decimal:
        """Return how much less than the list price one unit costs on this price list."""
        return product.unit_price - self.price_for(product, quantity, on)

    def _contract_price(self, sku: str, quantity: int) -> Decimal | None:
        price = self._prices.get(sku)
        for minimum, break_price in self._breaks.get(sku, ()):
            if quantity >= minimum:
                price = break_price
        return price

    def to_rows(self) -> list[dict[str, str]]:
        """Return the price list as rows of text: the contract prices first, then the quantity breaks, each sorted by SKU.

        A row has sku, price and, for a break, min_quantity. from_rows reads the rows back.
        """
        rows = [{"sku": sku, "price": str(price)} for sku, price in sorted(self._prices.items())]
        for sku, pairs in sorted(self._breaks.items()):
            rows += [{"sku": sku, "min_quantity": str(minimum), "price": str(price)} for minimum, price in pairs]
        return rows

    @classmethod
    def from_rows(cls, rows: Sequence[Mapping[str, str]]) -> "PriceList":
        """Build a price list from the rows of to_rows.

        Raises:
            ValueError: If a row has no sku or price, or a number is not valid.
        """
        prices: dict[str, Decimal] = {}
        breaks: dict[str, list[tuple[int, Decimal]]] = {}
        for row in rows:
            if not row.get("sku", "").strip() or not row.get("price", "").strip():
                raise ValueError("a price list row needs a sku and a price")
            price = parse_amount(row["price"])
            if row.get("min_quantity", "").strip():
                breaks.setdefault(row["sku"], []).append((int(row["min_quantity"]), price))
            else:
                prices[row["sku"]] = price
        return cls(prices, breaks=breaks)

    def below_cost(self, products: Sequence[Product], quantity: int = 1) -> tuple[Product, ...]:
        """Return the products that this price list sells for less than they cost, in the order given.

        Products without a cost price are left out. The price counts the quantity breaks for the quantity.
        """
        return tuple(
            product
            for product in products
            if product.cost_price is not None and self.price_for(product, quantity) < product.cost_price
        )

    def skus(self) -> tuple[str, ...]:
        """Return the SKUs the price list has a price or a quantity break for, sorted."""
        return tuple(sorted(self._skus()))

    def merged_with(self, other: "PriceList") -> "PriceList":
        """Return a price list that holds the prices of both. Where both have a price, the lower one wins.

        Quantity breaks of both lists are kept. The result is valid on the days both lists are valid.
        """
        prices = dict(self._prices)
        for sku, price in other._prices.items():
            prices[sku] = min(price, prices.get(sku, price))
        breaks = {sku: list(pairs) for sku, pairs in self._breaks.items()}
        for sku, pairs in other._breaks.items():
            combined = {minimum: price for minimum, price in breaks.get(sku, [])}
            for minimum, price in pairs:
                combined[minimum] = min(price, combined.get(minimum, price))
            breaks[sku] = list(combined.items())
        starts = [day for day in (self._valid_from, other._valid_from) if day is not None]
        ends = [day for day in (self._valid_until, other._valid_until) if day is not None]
        return PriceList(prices, valid_from=max(starts, default=None), valid_until=min(ends, default=None), breaks=breaks)

    def savings_table(self, products: Sequence[Product], quantity: int = 1) -> dict[str, Decimal]:
        """Return how much each product costs less than the list price, by SKU. Products without a saving are left out."""
        table = {product.sku: self.saving_for(product, quantity) for product in products}
        return {sku: saving for sku, saving in table.items() if saving > 0}

    def __contains__(self, sku: object) -> bool:
        return isinstance(sku, str) and normalize_sku(sku) in self._skus()

    def __len__(self) -> int:
        return len(self._skus())

    def _skus(self) -> set[str]:
        return set(self._prices) | set(self._breaks)


def _clean_breaks(sku: str, pairs: Sequence[tuple[int, Decimal]]) -> tuple[tuple[int, Decimal], ...]:
    cleaned = []
    for minimum, price in sorted(pairs, key=lambda pair: pair[0]):
        if isinstance(minimum, bool) or not isinstance(minimum, int) or minimum < 2:
            raise ValueError(f"a quantity break of {sku} must start at 2 units or more")
        if cleaned and cleaned[-1][0] == minimum:
            raise ValueError(f"{sku} has two breaks at {minimum} units")
        cleaned.append((minimum, to_non_negative(price, f"break price of {sku}")))
    return tuple(cleaned)


# Countries of the European Union, for the reverse charge rule.
EU_COUNTRIES = frozenset(
    "AT BE BG CY CZ DE DK EE ES FI FR GR HR HU IE IT LT LU LV MT NL PL PT RO SE SI SK".split()
)


class TaxTable:
    """Tax rates by jurisdiction, with rate changes over time.

    Keys are a country code ("DE") or a country and region code joined by a
    hyphen ("US-CA"). Region rates win over country rates.

    home_country is the country of the seller. It is empty when the seller
    has no home country. Sales to a business in another EU country are
    reverse charged: the seller charges no tax and the buyer pays it. That
    needs a home country.

    A table never changes. with_change returns a new table that has a rate
    change from a given day on.
    """

    def __init__(
        self,
        rates_by_jurisdiction: Mapping[str, TaxRates],
        *,
        home_country: str = "",
        changes: Mapping[str, tuple[tuple[date, TaxRates], ...]] | None = None,
    ) -> None:
        self._rates = {key.strip().upper(): rates for key, rates in rates_by_jurisdiction.items()}
        self._changes = dict(changes or {})
        self._home_country = home_country.strip().upper()

    @property
    def home_country(self) -> str:
        return self._home_country

    def jurisdiction_for(self, address: Address) -> str:
        """Return the key of the jurisdiction that taxes the address.

        Raise UnknownJurisdictionError if the table has no rates for it.
        """
        for key in jurisdiction_keys(address):
            if key in self._rates:
                return key
        raise UnknownJurisdictionError(f"no tax rates for {address.country} {address.region}".strip())

    def jurisdictions(self) -> tuple[str, ...]:
        """Return the keys of all jurisdictions, sorted."""
        return tuple(sorted(self._rates))

    def rates_for(self, address: Address, on: date | None = None) -> TaxRates:
        """Return the rates for an address, or raise UnknownJurisdictionError.

        With a day, the rates that were in force on that day. Without one, the
        rates the table was built with.
        """
        key = self.jurisdiction_for(address)
        if on is None:
            return self._rates[key]
        return self._rates_on(key, on)

    def covers(self, address: Address) -> bool:
        """Return True if the table has rates for the address."""
        return any(key in self._rates for key in jurisdiction_keys(address))

    def with_change(self, jurisdiction: str, rates: TaxRates, effective_from: date) -> "TaxTable":
        """Return a copy of the table where a jurisdiction has other rates from a day on.

        Changes may be added in any order. Raise UnknownJurisdictionError if
        the jurisdiction is not in the table.
        """
        key = jurisdiction.strip().upper()
        if key not in self._rates:
            raise UnknownJurisdictionError(f"no tax rates for {jurisdiction}")
        history = sorted([*self._changes.get(key, ()), (effective_from, rates)], key=lambda change: change[0])
        return TaxTable(self._rates, home_country=self._home_country, changes={**self._changes, key: tuple(history)})

    def with_rates(self, jurisdiction: str, rates: TaxRates) -> "TaxTable":
        """Return a copy of the table that has rates for one more jurisdiction, or other rates for one it has."""
        return TaxTable(
            {**self._rates, jurisdiction.strip().upper(): rates},
            home_country=self._home_country,
            changes=self._changes,
        )

    def without(self, jurisdiction: str) -> "TaxTable":
        """Return a copy of the table without a jurisdiction and its rate changes.

        Raise UnknownJurisdictionError if the table does not have it.
        """
        key = jurisdiction.strip().upper()
        if key not in self._rates:
            raise UnknownJurisdictionError(f"no tax rates for {jurisdiction}")
        rates = {name: value for name, value in self._rates.items() if name != key}
        changes = {name: value for name, value in self._changes.items() if name != key}
        return TaxTable(rates, home_country=self._home_country, changes=changes)

    def history(self, jurisdiction: str) -> tuple[tuple[date | None, TaxRates], ...]:
        """Return the rates of a jurisdiction over time, earliest first.

        The first entry has no day: they are the rates the table was built
        with. Later entries are the rate changes with their first day.

        Raise UnknownJurisdictionError if the table does not have the jurisdiction.
        """
        key = jurisdiction.strip().upper()
        if key not in self._rates:
            raise UnknownJurisdictionError(f"no tax rates for {jurisdiction}")
        return ((None, self._rates[key]), *self._changes.get(key, ()))

    def changes_on(self, day: date) -> dict[str, TaxRates]:
        """Return the jurisdictions whose rates change on a day, with their new rates."""
        return {
            key: rates
            for key, changes in sorted(self._changes.items())
            for effective_from, rates in changes
            if effective_from == day
        }

    def countries(self) -> tuple[str, ...]:
        """Return the countries the table has rates for, sorted. A region such as US-CA counts as its country."""
        return tuple(sorted({key.split("-", 1)[0] for key in self._rates}))

    def to_rows(self) -> list[dict[str, str]]:
        """Return the rates the table was built with as rows of text fields: jurisdiction, standard and reduced, as percentages.

        Rate changes over time and the home country are not part of the rows.
        """
        return [
            {
                "jurisdiction": key,
                "standard": f"{(self._rates[key].standard * 100).normalize():f}",
                "reduced": f"{(self._rates[key].reduced * 100).normalize():f}",
            }
            for key in sorted(self._rates)
        ]

    @classmethod
    def from_rows(cls, rows: Iterable[Mapping[str, str]], *, home_country: str = "") -> "TaxTable":
        """Build a table from rows with jurisdiction, standard and reduced as percentages, such as "19" and "7".

        Raises:
            ValueError: If a row misses a field, a percentage is not a number, or a jurisdiction is listed twice.
        """
        rates: dict[str, TaxRates] = {}
        for number, row in enumerate(rows, start=1):
            for field in ("jurisdiction", "standard", "reduced"):
                if not row.get(field, "").strip():
                    raise ValueError(f"row {number} is missing {field}")
            key = row["jurisdiction"].strip().upper()
            if key in rates:
                raise ValueError(f"row {number} lists {key} again")
            try:
                rates[key] = TaxRates.from_percent(parse_amount(row["standard"]), parse_amount(row["reduced"]))
            except ValueError as error:
                raise ValueError(f"row {number}: {error}") from None
        return cls(rates, home_country=home_country)

    def differences_to(self, other: "TaxTable") -> dict[str, str]:
        """Say how another table differs from this one, by jurisdiction: "added", "removed" or "changed".

        Jurisdictions that are equal in both are left out. Rate changes over time are not compared.
        """
        differences = {}
        for key in sorted(set(self._rates) | set(other._rates)):
            if key not in self._rates:
                differences[key] = "added"
            elif key not in other._rates:
                differences[key] = "removed"
            elif self._rates[key] != other._rates[key]:
                differences[key] = "changed"
        return differences

    def highest_standard_rate(self) -> tuple[str, Decimal] | None:
        """Return the jurisdiction with the highest standard rate and that rate, or None for an empty table.

        On a tie the jurisdiction that sorts first wins.
        """
        if not self._rates:
            return None
        key = min(self._rates, key=lambda name: (-self._rates[name].standard, name))
        return key, self._rates[key].standard

    def zero_tax_jurisdictions(self) -> tuple[str, ...]:
        """Return the jurisdictions where neither rate charges tax, sorted."""
        return tuple(key for key in sorted(self._rates) if self._rates[key].is_zero)

    def is_reverse_charge(self, customer: Customer) -> bool:
        """Return True if sales to the customer are reverse charged.

        That is the case when the table has a home country, and the customer
        has a VAT ID of another EU country and lives in an EU country.
        """
        return bool(
            self._home_country
            and customer.vat_id
            and customer.vat_country in EU_COUNTRIES
            and customer.vat_country != self._home_country
            and customer.address.country in EU_COUNTRIES
        )

    def _rates_on(self, key: str, on: date) -> TaxRates:
        history = self._changes.get(key, ())
        position = bisect_right([day for day, _ in history], on)
        return history[position - 1][1] if position else self._rates[key]


def jurisdiction_keys(address: Address) -> list[str]:
    """Keys to look up for an address, most specific first."""
    if address.region:
        return [address.code, address.country]
    return [address.country]


# Example rates for the jurisdictions the library ships with. They are sample
# figures for this library, not tax advice. The standard rate is for most goods
# and the reduced rate for food, books and similar goods.
EUROPEAN_RATES = {
    "AT": TaxRates(standard=Decimal("0.20"), reduced=Decimal("0.10")),  # Austria
    "BE": TaxRates(standard=Decimal("0.21"), reduced=Decimal("0.06")),  # Belgium
    "BG": TaxRates(standard=Decimal("0.20"), reduced=Decimal("0.09")),  # Bulgaria
    "CY": TaxRates(standard=Decimal("0.19"), reduced=Decimal("0.09")),  # Cyprus
    "CZ": TaxRates(standard=Decimal("0.21"), reduced=Decimal("0.12")),  # Czechia
    "DE": TaxRates(standard=Decimal("0.19"), reduced=Decimal("0.07")),  # Germany
    "DK": TaxRates(standard=Decimal("0.25"), reduced=Decimal("0.25")),  # Denmark
    "EE": TaxRates(standard=Decimal("0.22"), reduced=Decimal("0.09")),  # Estonia
    "ES": TaxRates(standard=Decimal("0.21"), reduced=Decimal("0.10")),  # Spain
    "FI": TaxRates(standard=Decimal("0.255"), reduced=Decimal("0.14")),  # Finland
    "FR": TaxRates(standard=Decimal("0.20"), reduced=Decimal("0.055")),  # France
    "GR": TaxRates(standard=Decimal("0.24"), reduced=Decimal("0.13")),  # Greece
    "HR": TaxRates(standard=Decimal("0.25"), reduced=Decimal("0.13")),  # Croatia
    "HU": TaxRates(standard=Decimal("0.27"), reduced=Decimal("0.18")),  # Hungary
    "IE": TaxRates(standard=Decimal("0.23"), reduced=Decimal("0.135")),  # Ireland
    "IT": TaxRates(standard=Decimal("0.22"), reduced=Decimal("0.10")),  # Italy
    "LT": TaxRates(standard=Decimal("0.21"), reduced=Decimal("0.09")),  # Lithuania
    "LU": TaxRates(standard=Decimal("0.17"), reduced=Decimal("0.08")),  # Luxembourg
    "LV": TaxRates(standard=Decimal("0.21"), reduced=Decimal("0.12")),  # Latvia
    "MT": TaxRates(standard=Decimal("0.18"), reduced=Decimal("0.05")),  # Malta
    "NL": TaxRates(standard=Decimal("0.21"), reduced=Decimal("0.09")),  # Netherlands
    "PL": TaxRates(standard=Decimal("0.23"), reduced=Decimal("0.08")),  # Poland
    "PT": TaxRates(standard=Decimal("0.23"), reduced=Decimal("0.06")),  # Portugal
    "RO": TaxRates(standard=Decimal("0.19"), reduced=Decimal("0.09")),  # Romania
    "SE": TaxRates(standard=Decimal("0.25"), reduced=Decimal("0.12")),  # Sweden
    "SI": TaxRates(standard=Decimal("0.22"), reduced=Decimal("0.095")),  # Slovenia
    "SK": TaxRates(standard=Decimal("0.23"), reduced=Decimal("0.10")),  # Slovakia
}


# Other European countries.
OTHER_RATES = {
    "CH": TaxRates(standard=Decimal("0.081"), reduced=Decimal("0.026")),  # Switzerland
    "GB": TaxRates(standard=Decimal("0.20"), reduced=Decimal("0.05")),  # United Kingdom
    "IS": TaxRates(standard=Decimal("0.24"), reduced=Decimal("0.11")),  # Iceland
    "NO": TaxRates(standard=Decimal("0.25"), reduced=Decimal("0.15")),  # Norway
}


# United States: sales tax by state. Food and books are mostly not taxed, so the reduced rate is zero.
US_STATE_RATES = {
    "US-AK": TaxRates(standard=Decimal("0"), reduced=Decimal("0")),  # Alaska
    "US-AL": TaxRates(standard=Decimal("0.04"), reduced=Decimal("0")),  # Alabama
    "US-AR": TaxRates(standard=Decimal("0.065"), reduced=Decimal("0")),  # Arkansas
    "US-AZ": TaxRates(standard=Decimal("0.056"), reduced=Decimal("0")),  # Arizona
    "US-CA": TaxRates(standard=Decimal("0.0725"), reduced=Decimal("0")),  # California
    "US-CO": TaxRates(standard=Decimal("0.029"), reduced=Decimal("0")),  # Colorado
    "US-CT": TaxRates(standard=Decimal("0.0635"), reduced=Decimal("0")),  # Connecticut
    "US-DE": TaxRates(standard=Decimal("0"), reduced=Decimal("0")),  # Delaware
    "US-FL": TaxRates(standard=Decimal("0.06"), reduced=Decimal("0")),  # Florida
    "US-GA": TaxRates(standard=Decimal("0.04"), reduced=Decimal("0")),  # Georgia
    "US-HI": TaxRates(standard=Decimal("0.04"), reduced=Decimal("0")),  # Hawaii
    "US-IA": TaxRates(standard=Decimal("0.06"), reduced=Decimal("0")),  # Iowa
    "US-ID": TaxRates(standard=Decimal("0.06"), reduced=Decimal("0")),  # Idaho
    "US-IL": TaxRates(standard=Decimal("0.0625"), reduced=Decimal("0")),  # Illinois
    "US-IN": TaxRates(standard=Decimal("0.07"), reduced=Decimal("0")),  # Indiana
    "US-KS": TaxRates(standard=Decimal("0.065"), reduced=Decimal("0")),  # Kansas
    "US-KY": TaxRates(standard=Decimal("0.06"), reduced=Decimal("0")),  # Kentucky
    "US-LA": TaxRates(standard=Decimal("0.0445"), reduced=Decimal("0")),  # Louisiana
    "US-MA": TaxRates(standard=Decimal("0.0625"), reduced=Decimal("0")),  # Massachusetts
    "US-MD": TaxRates(standard=Decimal("0.06"), reduced=Decimal("0")),  # Maryland
    "US-ME": TaxRates(standard=Decimal("0.055"), reduced=Decimal("0")),  # Maine
    "US-MI": TaxRates(standard=Decimal("0.06"), reduced=Decimal("0")),  # Michigan
    "US-MN": TaxRates(standard=Decimal("0.06875"), reduced=Decimal("0")),  # Minnesota
    "US-MO": TaxRates(standard=Decimal("0.04225"), reduced=Decimal("0")),  # Missouri
    "US-MS": TaxRates(standard=Decimal("0.07"), reduced=Decimal("0")),  # Mississippi
    "US-MT": TaxRates(standard=Decimal("0"), reduced=Decimal("0")),  # Montana
    "US-NC": TaxRates(standard=Decimal("0.0475"), reduced=Decimal("0")),  # North Carolina
    "US-ND": TaxRates(standard=Decimal("0.05"), reduced=Decimal("0")),  # North Dakota
    "US-NE": TaxRates(standard=Decimal("0.055"), reduced=Decimal("0")),  # Nebraska
    "US-NH": TaxRates(standard=Decimal("0"), reduced=Decimal("0")),  # New Hampshire
    "US-NJ": TaxRates(standard=Decimal("0.06625"), reduced=Decimal("0")),  # New Jersey
    "US-NM": TaxRates(standard=Decimal("0.04875"), reduced=Decimal("0")),  # New Mexico
    "US-NV": TaxRates(standard=Decimal("0.0685"), reduced=Decimal("0")),  # Nevada
    "US-NY": TaxRates(standard=Decimal("0.04"), reduced=Decimal("0")),  # New York
    "US-OH": TaxRates(standard=Decimal("0.0575"), reduced=Decimal("0")),  # Ohio
    "US-OK": TaxRates(standard=Decimal("0.045"), reduced=Decimal("0")),  # Oklahoma
    "US-OR": TaxRates(standard=Decimal("0"), reduced=Decimal("0")),  # Oregon
    "US-PA": TaxRates(standard=Decimal("0.06"), reduced=Decimal("0")),  # Pennsylvania
    "US-RI": TaxRates(standard=Decimal("0.07"), reduced=Decimal("0")),  # Rhode Island
    "US-SC": TaxRates(standard=Decimal("0.06"), reduced=Decimal("0")),  # South Carolina
    "US-SD": TaxRates(standard=Decimal("0.042"), reduced=Decimal("0")),  # South Dakota
    "US-TN": TaxRates(standard=Decimal("0.07"), reduced=Decimal("0")),  # Tennessee
    "US-TX": TaxRates(standard=Decimal("0.0625"), reduced=Decimal("0")),  # Texas
    "US-UT": TaxRates(standard=Decimal("0.0485"), reduced=Decimal("0")),  # Utah
    "US-VA": TaxRates(standard=Decimal("0.043"), reduced=Decimal("0")),  # Virginia
    "US-VT": TaxRates(standard=Decimal("0.06"), reduced=Decimal("0")),  # Vermont
    "US-WA": TaxRates(standard=Decimal("0.065"), reduced=Decimal("0")),  # Washington
    "US-WI": TaxRates(standard=Decimal("0.05"), reduced=Decimal("0")),  # Wisconsin
    "US-WV": TaxRates(standard=Decimal("0.06"), reduced=Decimal("0")),  # West Virginia
    "US-WY": TaxRates(standard=Decimal("0.04"), reduced=Decimal("0")),  # Wyoming
}


# Canada: the federal tax and the provincial tax together. Books are zero-rated.
CANADIAN_RATES = {
    "CA-AB": TaxRates(standard=Decimal("0.05"), reduced=Decimal("0")),  # Alberta
    "CA-BC": TaxRates(standard=Decimal("0.12"), reduced=Decimal("0.05")),  # British Columbia
    "CA-MB": TaxRates(standard=Decimal("0.12"), reduced=Decimal("0.05")),  # Manitoba
    "CA-NB": TaxRates(standard=Decimal("0.15"), reduced=Decimal("0")),  # New Brunswick
    "CA-NL": TaxRates(standard=Decimal("0.15"), reduced=Decimal("0")),  # Newfoundland and Labrador
    "CA-NS": TaxRates(standard=Decimal("0.15"), reduced=Decimal("0")),  # Nova Scotia
    "CA-ON": TaxRates(standard=Decimal("0.13"), reduced=Decimal("0")),  # Ontario
    "CA-PE": TaxRates(standard=Decimal("0.15"), reduced=Decimal("0")),  # Prince Edward Island
    "CA-QC": TaxRates(standard=Decimal("0.14975"), reduced=Decimal("0")),  # Quebec
    "CA-SK": TaxRates(standard=Decimal("0.11"), reduced=Decimal("0.05")),  # Saskatchewan
}


# Australia: one goods and services tax for the whole country. Basic food is not taxed.
AUSTRALIAN_RATES = {"AU": TaxRates(standard=Decimal("0.10"), reduced=Decimal("0"))}


SAMPLE_RATES = {**EUROPEAN_RATES, **OTHER_RATES, **US_STATE_RATES, **CANADIAN_RATES, **AUSTRALIAN_RATES}


# Names of the jurisdictions, for documents and reports.
JURISDICTION_NAMES = {
    "AT": "Austria",
    "BE": "Belgium",
    "BG": "Bulgaria",
    "CH": "Switzerland",
    "CY": "Cyprus",
    "CZ": "Czechia",
    "DE": "Germany",
    "DK": "Denmark",
    "EE": "Estonia",
    "ES": "Spain",
    "FI": "Finland",
    "FR": "France",
    "GB": "United Kingdom",
    "GR": "Greece",
    "HR": "Croatia",
    "HU": "Hungary",
    "IE": "Ireland",
    "IS": "Iceland",
    "IT": "Italy",
    "LT": "Lithuania",
    "LU": "Luxembourg",
    "LV": "Latvia",
    "MT": "Malta",
    "NL": "Netherlands",
    "NO": "Norway",
    "PL": "Poland",
    "PT": "Portugal",
    "RO": "Romania",
    "SE": "Sweden",
    "SI": "Slovenia",
    "SK": "Slovakia",
    "US-AK": "Alaska, United States",
    "US-AL": "Alabama, United States",
    "US-AR": "Arkansas, United States",
    "US-AZ": "Arizona, United States",
    "US-CA": "California, United States",
    "US-CO": "Colorado, United States",
    "US-CT": "Connecticut, United States",
    "US-DE": "Delaware, United States",
    "US-FL": "Florida, United States",
    "US-GA": "Georgia, United States",
    "US-HI": "Hawaii, United States",
    "US-IA": "Iowa, United States",
    "US-ID": "Idaho, United States",
    "US-IL": "Illinois, United States",
    "US-IN": "Indiana, United States",
    "US-KS": "Kansas, United States",
    "US-KY": "Kentucky, United States",
    "US-LA": "Louisiana, United States",
    "US-MA": "Massachusetts, United States",
    "US-MD": "Maryland, United States",
    "US-ME": "Maine, United States",
    "US-MI": "Michigan, United States",
    "US-MN": "Minnesota, United States",
    "US-MO": "Missouri, United States",
    "US-MS": "Mississippi, United States",
    "US-MT": "Montana, United States",
    "US-NC": "North Carolina, United States",
    "US-ND": "North Dakota, United States",
    "US-NE": "Nebraska, United States",
    "US-NH": "New Hampshire, United States",
    "US-NJ": "New Jersey, United States",
    "US-NM": "New Mexico, United States",
    "US-NV": "Nevada, United States",
    "US-NY": "New York, United States",
    "US-OH": "Ohio, United States",
    "US-OK": "Oklahoma, United States",
    "US-OR": "Oregon, United States",
    "US-PA": "Pennsylvania, United States",
    "US-RI": "Rhode Island, United States",
    "US-SC": "South Carolina, United States",
    "US-SD": "South Dakota, United States",
    "US-TN": "Tennessee, United States",
    "US-TX": "Texas, United States",
    "US-UT": "Utah, United States",
    "US-VA": "Virginia, United States",
    "US-VT": "Vermont, United States",
    "US-WA": "Washington, United States",
    "US-WI": "Wisconsin, United States",
    "US-WV": "West Virginia, United States",
    "US-WY": "Wyoming, United States",
    "CA-AB": "Alberta, Canada",
    "CA-BC": "British Columbia, Canada",
    "CA-MB": "Manitoba, Canada",
    "CA-NB": "New Brunswick, Canada",
    "CA-NL": "Newfoundland and Labrador, Canada",
    "CA-NS": "Nova Scotia, Canada",
    "CA-ON": "Ontario, Canada",
    "CA-PE": "Prince Edward Island, Canada",
    "CA-QC": "Quebec, Canada",
    "CA-SK": "Saskatchewan, Canada",
    "AU": "Australia",
}


# The default seller lives in Germany, so sales to businesses in other EU countries are reverse charged.
DEFAULT_TAX_TABLE = TaxTable(SAMPLE_RATES, home_country="DE")


def jurisdiction_name(key: str) -> str:
    """Return the name of a jurisdiction key such as "US-CA". An unknown key comes back as it is, in upper case."""
    cleaned = key.strip().upper()
    return JURISDICTION_NAMES.get(cleaned, cleaned)


class TaxTreatment(Enum):
    """How the tax of a document is handled."""

    TAXED = "taxed"
    EXEMPT = "exempt"
    REVERSE_CHARGE = "reverse charge"
    NO_CUSTOMER = "no customer"


def tax_treatment(customer: Customer | None, tax_table: TaxTable) -> TaxTreatment:
    """Return how documents for a customer are taxed under a tax table.

    A tax exempt customer is exempt, also when the customer has a VAT ID.
    """
    if customer is None:
        return TaxTreatment.NO_CUSTOMER
    if customer.tax_exempt:
        return TaxTreatment.EXEMPT
    if tax_table.is_reverse_charge(customer):
        return TaxTreatment.REVERSE_CHARGE
    return TaxTreatment.TAXED


def tax_rates_for(customer: Customer | None, tax_table: TaxTable, on: date | None = None) -> TaxRates | None:
    """Rates to charge the customer on a day, or None when the document carries no tax.

    Raise UnknownJurisdictionError for a taxable customer the table does not cover.
    """
    if tax_treatment(customer, tax_table) is not TaxTreatment.TAXED:
        return None
    return tax_table.rates_for(customer.address, on)


def explain_treatment(customer: Customer | None, tax_table: TaxTable, on: date | None = None) -> str:
    """Return in a sentence how documents for a customer are taxed and why.

    Support staff use it to answer "why is there no tax on my invoice".
    """
    treatment = tax_treatment(customer, tax_table)
    if treatment is TaxTreatment.NO_CUSTOMER:
        return "Documents without a customer carry no tax."
    if treatment is TaxTreatment.EXEMPT:
        return f"{customer.name} is tax exempt, so documents carry no tax."
    if treatment is TaxTreatment.REVERSE_CHARGE:
        return (
            f"{customer.name} has VAT ID {customer.vat_id} in another EU country than the seller "
            f"({tax_table.home_country}), so the buyer pays the tax: reverse charge."
        )
    rates = tax_table.rates_for(customer.address, on)
    return f"{customer.name} is taxed in {tax_table.jurisdiction_for(customer.address)}: {rates.describe()}."


def treatment_counts(customers: Iterable[Customer | None], tax_table: TaxTable) -> dict[TaxTreatment, int]:
    """Count how many customers fall under each tax treatment. Every treatment is in the result, with zero for none."""
    counts = {treatment: 0 for treatment in TaxTreatment}
    for customer in customers:
        counts[tax_treatment(customer, tax_table)] += 1
    return counts


@dataclass(frozen=True)
class TaxLine:
    """Tax charged on the goods of one tax category."""

    category: TaxCategory
    rate: Decimal
    taxable_amount: Decimal
    tax: Decimal

    def label(self) -> str:
        """Return what the line is for, as documents print it: "Tax standard 19% on 100.00"."""
        return f"Tax {self.category.value} {format_percent(self.rate)} on {format_amount(self.taxable_amount)}"


def split_net(category_subtotals: Mapping[TaxCategory, Decimal], net: Decimal) -> dict[TaxCategory, Decimal]:
    """Split net over the tax categories in proportion to their subtotals.

    Zero-rated goods keep their full price, and the other categories share
    what is left of net. Each share is rounded to cents. The last category
    takes what is left, so the shares add up.

    Args:
        category_subtotals: Subtotal of each category that has lines, in
            TaxCategory order.
        net: The subtotal after all discounts.

    Returns:
        The taxable amount of each category in category_subtotals.
    """
    shared = dict(category_subtotals)
    zero_rated = shared.pop(TaxCategory.ZERO, ZERO)
    shared_subtotal = sum_amounts(shared.values())
    shared_net = net - zero_rated
    amounts = {TaxCategory.ZERO: zero_rated} if TaxCategory.ZERO in category_subtotals else {}
    if shared_subtotal == 0:
        return amounts
    remaining = shared_net
    last_category = list(shared)[-1]
    for category, category_subtotal in shared.items():
        if category is last_category:
            amounts[category] = remaining
        else:
            share = round_to_cents(shared_net * category_subtotal / shared_subtotal)
            amounts[category] = share
            remaining -= share
    return amounts


def tax_lines(
    category_subtotals: Mapping[TaxCategory, Decimal], net: Decimal, rates: TaxRates
) -> tuple[TaxLine, ...]:
    """Return the tax on each category that has a rate above zero.

    The tax on one category is its taxable amount times its rate, rounded to
    cents with ties rounded away from zero.
    """
    lines = []
    for category, taxable_amount in split_net(category_subtotals, net).items():
        rate = rates.rate_for(category)
        if rate > 0:
            lines.append(TaxLine(category, rate, taxable_amount, round_to_cents(taxable_amount * rate)))
    return tuple(lines)


def effective_rate(tax: Decimal, net: Decimal) -> Decimal:
    """Return the tax as a fraction of the net. A net of zero gives zero.

    Documents with several tax categories use it to show the rate they pay on average.
    """
    if net <= 0:
        return ZERO
    return tax / net


@dataclass(frozen=True)
class TaxSummary:
    """The tax lines of a document in short: what was taxed, the tax, and the average rate."""

    taxable: Decimal
    tax: Decimal

    @property
    def average_rate(self) -> Decimal:
        """The tax as a fraction of the taxable amount, zero when nothing is taxed."""
        return effective_rate(self.tax, self.taxable)


def tax_summary(lines: Iterable[TaxLine]) -> TaxSummary:
    """Add up tax lines."""
    lines = list(lines)
    return TaxSummary(sum_amounts(line.taxable_amount for line in lines), sum_amounts(line.tax for line in lines))


def merge_tax_lines(lines: Iterable[TaxLine]) -> tuple[TaxLine, ...]:
    """Join tax lines of the same category and rate into one line.

    The taxable amounts and the tax are added. The lines come back in the
    order of their first appearance. Use it to combine the tax lines of
    several documents.
    """
    merged: dict[tuple[TaxCategory, Decimal], TaxLine] = {}
    for line in lines:
        key = (line.category, line.rate)
        if key in merged:
            old = merged[key]
            merged[key] = TaxLine(line.category, line.rate, old.taxable_amount + line.taxable_amount, old.tax + line.tax)
        else:
            merged[key] = line
    return tuple(merged.values())


def net_from_gross(gross: Decimal, rate: Decimal) -> Decimal:
    """Return the amount without tax, for a gross amount that includes tax at a rate.

    The result is rounded to cents. A gross price of 119.00 at 19% has a net of 100.00.
    """
    return round_to_cents(gross / (1 + rate))


def tax_from_gross(gross: Decimal, rate: Decimal) -> Decimal:
    """Return the tax inside a gross amount: the gross amount less its net."""
    return gross - net_from_gross(gross, rate)


# Share of the subtotal that each tier takes off, as a fraction.
TIER_DISCOUNT_RATES = {
    CustomerTier.STANDARD: ZERO,
    CustomerTier.SILVER: Decimal("0.05"),
    CustomerTier.GOLD: Decimal("0.10"),
}


def tier_discount_rate(customer: Customer | None) -> Decimal:
    """Return the loyalty discount rate of a customer. No customer gets the standard rate."""
    tier = customer.tier if customer else CustomerTier.STANDARD
    return TIER_DISCOUNT_RATES[tier]


def tier_discount(subtotal: Decimal, customer: Customer | None) -> Decimal:
    """Return the loyalty discount on a subtotal, rounded to cents."""
    return round_to_cents(subtotal * tier_discount_rate(customer))


# Spend over the last twelve months that earns each tier, highest tier first.
TIER_SPEND_THRESHOLDS = (
    (CustomerTier.GOLD, Decimal("20000.00")),
    (CustomerTier.SILVER, Decimal("5000.00")),
)


def tier_for_spend(spend: Decimal) -> CustomerTier:
    """Return the highest tier that a spend over twelve months earns.

    A spend exactly at a threshold earns the tier.
    """
    for tier, threshold in TIER_SPEND_THRESHOLDS:
        if spend >= threshold:
            return tier
    return CustomerTier.STANDARD


def spend_to_next_tier(spend: Decimal) -> Decimal | None:
    """Return how much more must be spent to reach the next tier, or None when the top tier is reached."""
    missing = [threshold - spend for _, threshold in TIER_SPEND_THRESHOLDS if threshold > spend]
    return min(missing) if missing else None


def tier_benefits(tier: CustomerTier) -> str:
    """Return what a tier gets in one sentence: the discount, the payment terms and the credit limit."""
    from invoicing.invoice import PAYMENT_TERMS_DAYS

    return (
        f"{(TIER_DISCOUNT_RATES[tier] * 100).normalize():f}% discount, "
        f"{PAYMENT_TERMS_DAYS[tier]} days to pay, credit limit {TIER_CREDIT_LIMITS[tier]}"
    )


def tier_ladder() -> tuple[tuple[CustomerTier, Decimal], ...]:
    """Return the tiers from the lowest to the highest, each with the spend over twelve months that earns it."""
    thresholds = dict(TIER_SPEND_THRESHOLDS)
    return tuple((tier, thresholds.get(tier, ZERO)) for tier in CustomerTier)


@dataclass(frozen=True)
class TierProgress:
    """How far a customer is from the next tier.

    spend is the spend over twelve months. next_tier is None at the top.
    missing is what is left to spend for the next tier. progress is the
    spend as a fraction of the threshold of the next tier, to four decimals, at most one.
    """

    earned_tier: CustomerTier
    next_tier: CustomerTier | None
    spend: Decimal
    missing: Decimal | None
    progress: Decimal


def tier_progress(spend: Decimal) -> TierProgress:
    """Return the tier a spend has earned and how far it is from the next one."""
    earned = tier_for_spend(spend)
    thresholds = tier_ladder()
    position = [tier for tier, _ in thresholds].index(earned)
    if position + 1 >= len(thresholds):
        return TierProgress(earned, None, spend, None, Decimal("1.0000"))
    next_tier, threshold = thresholds[position + 1]
    fraction = min(spend / threshold, Decimal("1")).quantize(Decimal("0.0001"))
    return TierProgress(earned, next_tier, spend, threshold - spend, fraction)


@dataclass(frozen=True)
class LoyaltyPolicy:
    """How loyalty points are earned, spent and lost.

    Customers earn points_per_currency_unit points for every whole currency
    unit of net revenue. A point is worth point_value when spent. Points
    expire expiry_days days after the day they were earned.
    """

    points_per_currency_unit: Decimal = Decimal("1")
    point_value: Decimal = Decimal("0.01")
    expiry_days: int = 365

    def __post_init__(self) -> None:
        for field in ("points_per_currency_unit", "point_value"):
            if getattr(self, field) <= 0:
                raise ValueError(f"{field} must be positive")
        if self.expiry_days < 1:
            raise ValueError("expiry_days must be at least 1")

    def points_for(self, net_revenue: Decimal) -> int:
        """Return the points a net revenue earns: whole currency units times the rate, rounded down."""
        return int(net_revenue.to_integral_value(rounding="ROUND_DOWN") * self.points_per_currency_unit)


@dataclass(frozen=True)
class PointsEntry:
    """Points earned or spent by one customer on one day. Spent points are negative."""

    customer_id: str
    points: int
    on: date
    reason: str


class LoyaltyBook:
    """The loyalty points of all customers.

    Points earned expire after the days of the policy, oldest first. A
    customer spends the oldest points first, so a spend never wastes points
    that are about to expire while newer ones are kept.
    """

    def __init__(self, policy: LoyaltyPolicy | None = None) -> None:
        self._policy = policy or LoyaltyPolicy()
        self._entries: list[PointsEntry] = []

    @property
    def policy(self) -> LoyaltyPolicy:
        return self._policy

    def earn(self, customer_id: str, net_revenue: Decimal, on: date, reason: str = "purchase") -> int:
        """Give a customer the points a net revenue earns, and return the points. Revenue of zero or less earns none."""
        points = self._policy.points_for(max(net_revenue, ZERO))
        if points:
            self._entries.append(PointsEntry(customer_id, points, on, reason))
        return points

    def balance(self, customer_id: str, on: date) -> int:
        """Return the points a customer can spend on a day: earned, not yet expired, less what was spent."""
        return sum(remaining for remaining, _ in self._open_lots(customer_id, on))

    def expiring(self, customer_id: str, on: date, within_days: int = 30) -> int:
        """Return how many points of a customer expire in the next days, counting from the day."""
        limit = on + timedelta(days=within_days)
        return sum(
            remaining
            for remaining, earned_on in self._open_lots(customer_id, on)
            if earned_on + timedelta(days=self._policy.expiry_days) <= limit
        )

    def spend(self, customer_id: str, points: int, on: date) -> Decimal:
        """Spend points of a customer and return what they are worth, rounded to cents.

        Raises:
            ValueError: If points is not positive or more than the customer can spend on the day.
        """
        if points <= 0:
            raise ValueError("points must be positive")
        available = self.balance(customer_id, on)
        if points > available:
            raise ValueError(f"customer {customer_id} has {available} points, cannot spend {points}")
        self._entries.append(PointsEntry(customer_id, -points, on, "spent"))
        return round_to_cents(points * self._policy.point_value)

    def history(self, customer_id: str) -> tuple[PointsEntry, ...]:
        """Return the entries of a customer in the order they were made."""
        return tuple(entry for entry in self._entries if entry.customer_id == customer_id)

    def _open_lots(self, customer_id: str, on: date) -> list[tuple[int, date]]:
        """Return the earned lots that can still be spent on a day as pairs of points left and earning day, oldest first."""
        earned = sorted(
            ((entry.points, entry.on) for entry in self._entries if entry.customer_id == customer_id and entry.points > 0 and entry.on <= on),
            key=lambda lot: lot[1],
        )
        spent = sum(-entry.points for entry in self._entries if entry.customer_id == customer_id and entry.points < 0 and entry.on <= on)
        lots = []
        for points, earned_on in earned:
            used = min(points, spent)
            spent -= used
            left = points - used
            if left and earned_on + timedelta(days=self._policy.expiry_days) > on:
                lots.append((left, earned_on))
        return lots


@dataclass(frozen=True)
class Coupon:
    """A promotion code that takes money off a document.

    A coupon takes off either a percentage, percent_off, or a fixed amount,
    amount_off. percent_off is above 0 and at most 100. It gives nothing when
    the amount it applies to is below minimum_subtotal. It is valid up to and
    including expires_on, if set, and from starts_on on, if set.

    max_discount caps what one document gets. eligible_tiers limits the coupon
    to customers of those tiers. An empty set means every tier. max_redemptions
    and max_per_customer limit how often a CouponBook hands the coupon out.
    """

    code: str
    percent_off: Decimal | None = None
    amount_off: Decimal | None = None
    minimum_subtotal: Decimal = ZERO
    expires_on: date | None = None
    starts_on: date | None = None
    max_discount: Decimal | None = None
    eligible_tiers: frozenset[CustomerTier] = frozenset()
    max_redemptions: int | None = None
    max_per_customer: int | None = None

    def __post_init__(self) -> None:
        code = self.code.strip().upper()
        if not code:
            raise ValueError("code must not be empty")
        if (self.percent_off is None) == (self.amount_off is None):
            raise ValueError("a coupon needs exactly one of percent_off and amount_off")
        if self.percent_off is not None:
            percent_off = to_positive(self.percent_off, "percent_off")
            if percent_off > HUNDRED:
                raise ValueError("percent_off must be above 0 and at most 100")
            object.__setattr__(self, "percent_off", percent_off)
        if self.amount_off is not None:
            object.__setattr__(self, "amount_off", to_positive(self.amount_off, "amount_off"))
        if self.starts_on is not None and self.expires_on is not None and self.expires_on < self.starts_on:
            raise ValueError("coupon expires before it starts")
        if self.max_discount is not None:
            object.__setattr__(self, "max_discount", to_positive(self.max_discount, "max_discount"))
        for field in ("max_redemptions", "max_per_customer"):
            limit = getattr(self, field)
            if limit is not None and (isinstance(limit, bool) or not isinstance(limit, int) or limit < 1):
                raise ValueError(f"{field} must be a whole number of 1 or more")
        object.__setattr__(self, "eligible_tiers", frozenset(self.eligible_tiers))
        object.__setattr__(self, "code", code)
        object.__setattr__(self, "minimum_subtotal", to_non_negative(self.minimum_subtotal, "minimum_subtotal"))

    @classmethod
    def parse(cls, text: str) -> "Coupon":
        """Read a coupon from a short text such as "SAVE10: 10% off from 50.00 until 2026-12-31" or "FIVE: 5.00 off".

        The text names the code, then the discount as a percent or an amount,
        and then, in any order, "from AMOUNT" for the minimum subtotal,
        "at most AMOUNT" for the cap, "until DAY" for the last day and
        "starting DAY" for the first day. describe() writes the same form.

        Raises:
            ValueError: If the text does not follow this form.
        """
        match = _COUPON_PATTERN.fullmatch(" ".join(text.split()))
        if match is None:
            raise ValueError(f"not a coupon: {text!r}")
        code, percent, amount, rest = match.groups()
        options = {"minimum_subtotal": ZERO, "max_discount": None, "expires_on": None, "starts_on": None}
        for key, value in _COUPON_OPTION.findall(rest or ""):
            if key == "from":
                options["minimum_subtotal"] = parse_amount(value)
            elif key == "at most":
                options["max_discount"] = parse_amount(value)
            elif key == "until":
                options["expires_on"] = date.fromisoformat(value)
            else:
                options["starts_on"] = date.fromisoformat(value)
        return cls(
            code,
            percent_off=Decimal(percent) if percent else None,
            amount_off=parse_amount(amount) if amount else None,
            **options,
        )

    def is_expired_on(self, day: date) -> bool:
        return self.expires_on is not None and day > self.expires_on

    def is_started_on(self, day: date) -> bool:
        return self.starts_on is None or day >= self.starts_on

    def is_valid_on(self, day: date) -> bool:
        """Return True if the coupon has started and has not expired on a day."""
        return self.is_started_on(day) and not self.is_expired_on(day)

    def allows(self, customer: Customer | None) -> bool:
        """Return True if the customer may use the coupon.

        A coupon without tier limits is open to everyone, also to documents
        without a customer. A coupon with tier limits needs a customer of one
        of those tiers.
        """
        if not self.eligible_tiers:
            return True
        return customer is not None and customer.tier in self.eligible_tiers

    def describe(self) -> str:
        """Return the coupon as a short text, such as "SAVE10: 10% off from 50.00"."""
        what = f"{self.percent_off.normalize():f}% off" if self.percent_off is not None else f"{self.amount_off} off"
        minimum = f" from {self.minimum_subtotal}" if self.minimum_subtotal else ""
        cap = f", at most {self.max_discount}" if self.max_discount is not None else ""
        until = f" until {self.expires_on.isoformat()}" if self.expires_on is not None else ""
        starting = f" starting {self.starts_on.isoformat()}" if self.starts_on is not None else ""
        return f"{self.code}: {what}{minimum}{cap}{until}{starting}"

    def discount_for(self, amount: Decimal) -> Decimal:
        """Return how much the coupon takes off amount, rounded to cents.

        The discount is never more than amount itself.
        """
        if amount < self.minimum_subtotal:
            return ZERO
        if self.percent_off is not None:
            discount = percent_of(amount, self.percent_off)
        else:
            discount = round_to_cents(min(self.amount_off, amount))
        if self.max_discount is not None:
            discount = min(discount, self.max_discount)
        return discount


_COUPON_PATTERN = re.compile(r"([A-Za-z0-9_-]+): (?:(\d+(?:\.\d+)?)% off|(\d+(?:\.\d+)?) off)((?:,? (?:from|at most|until|starting) \d(?:[\d.,-]*\d)?)*)")


_COUPON_OPTION = re.compile(r"(from|at most|until|starting) (\d(?:[\d.,-]*\d)?)")


def attach_coupon(current: Coupon | None, new: Coupon, day: date, customer: Customer | None = None) -> Coupon:
    """Return the coupon a document holds after it takes new on day.

    A document takes at most one coupon, and only while the coupon is valid.

    Args:
        current: The coupon the document holds now, if any.
        new: The coupon to attach.
        day: The date of the document.
        customer: The customer of the document. Coupons for some tiers check it.

    Raises:
        CouponError: If the document holds a coupon already, new is expired or
            not started on day, or the customer may not use it.
    """
    if current is not None:
        raise CouponError(f"coupon {current.code} is already applied")
    if new.is_expired_on(day):
        raise CouponError(f"coupon {new.code} expired on {new.expires_on}")
    if not new.is_started_on(day):
        raise CouponError(f"coupon {new.code} starts on {new.starts_on}")
    if not new.allows(customer):
        raise CouponError(f"coupon {new.code} is not open to this customer")
    return new


class CouponBook:
    """The coupons a business has issued, and how often each was redeemed.

    attach_coupon checks a coupon against one document. The book checks it
    against all documents: redeem hands a coupon out only while it has
    redemptions left, in total and for the customer.
    """

    def __init__(self, coupons: Iterable[Coupon] = ()) -> None:
        self._coupons: dict[str, Coupon] = {}
        self._redemptions: list[tuple[str, str]] = []
        for coupon in coupons:
            self.add(coupon)

    def add(self, coupon: Coupon) -> None:
        """Add a coupon. Raise CouponError if the book has a coupon with this code."""
        if coupon.code in self._coupons:
            raise CouponError(f"coupon {coupon.code} exists already")
        self._coupons[coupon.code] = coupon

    def get(self, code: str) -> Coupon:
        """Return the coupon with this code, ignoring case. Raise CouponError if there is none."""
        try:
            return self._coupons[code.strip().upper()]
        except KeyError:
            raise CouponError(f"unknown coupon {code.strip().upper()}") from None

    def redemptions(self, code: str, customer_id: str | None = None) -> int:
        """Return how often a coupon was redeemed, by all customers or by one."""
        coupon = self.get(code)
        return sum(
            1 for used, who in self._redemptions if used == coupon.code and (customer_id is None or who == customer_id)
        )

    def redeem(self, code: str, customer: Customer, day: date) -> Coupon:
        """Hand a coupon out to a customer on a day and count it.

        Raises:
            CouponError: If the code is unknown, the coupon is not valid on the
                day, the customer may not use it, or a redemption limit is reached.
        """
        coupon = self.get(code)
        if not coupon.is_valid_on(day):
            raise CouponError(f"coupon {coupon.code} is not valid on {day}")
        if not coupon.allows(customer):
            raise CouponError(f"coupon {coupon.code} is not open to customer {customer.customer_id}")
        if coupon.max_redemptions is not None and self.redemptions(code) >= coupon.max_redemptions:
            raise CouponError(f"coupon {coupon.code} is used up")
        if coupon.max_per_customer is not None and self.redemptions(code, customer.customer_id) >= coupon.max_per_customer:
            raise CouponError(f"customer {customer.customer_id} used coupon {coupon.code} too often")
        self._redemptions.append((coupon.code, customer.customer_id))
        return coupon

    def expiring_between(self, first: date, last: date) -> tuple[Coupon, ...]:
        """Return the coupons whose last valid day is from first to last, both days included, soonest first."""
        found = [coupon for coupon in self._coupons.values() if coupon.expires_on is not None and first <= coupon.expires_on <= last]
        return tuple(sorted(found, key=lambda coupon: (coupon.expires_on, coupon.code)))

    def usage_report(self) -> tuple[tuple[str, int, int | None], ...]:
        """Return how often each coupon was redeemed as triples of code, redemptions and the limit, most used first.

        The limit is None for a coupon without a limit. Ties are sorted by code.
        """
        rows = [(coupon.code, self.redemptions(coupon.code), coupon.max_redemptions) for coupon in self._coupons.values()]
        return tuple(sorted(rows, key=lambda row: (-row[1], row[0])))

    def purge_expired(self, day: date) -> tuple[Coupon, ...]:
        """Take the coupons that expired before a day out of the book and return them. Redemptions are kept for the report."""
        expired = tuple(coupon for coupon in self._coupons.values() if coupon.is_expired_on(day))
        for coupon in expired:
            del self._coupons[coupon.code]
        return expired

    def valid_on(self, day: date) -> tuple[Coupon, ...]:
        """Return the coupons that are valid on a day and not used up, in the order added."""
        return tuple(
            coupon
            for coupon in self._coupons.values()
            if coupon.is_valid_on(day)
            and (coupon.max_redemptions is None or self.redemptions(coupon.code) < coupon.max_redemptions)
        )

    def __contains__(self, code: object) -> bool:
        return isinstance(code, str) and code.strip().upper() in self._coupons

    def __len__(self) -> int:
        return len(self._coupons)


def generate_coupons(prefix: str, count: int, *, start: int = 1, width: int = 4, **terms) -> tuple[Coupon, ...]:
    """Make a batch of coupons that share their terms and have numbered codes: SPRING-0001, SPRING-0002 and so on.

    Give each code to one customer to make the coupons single use. terms are
    the other arguments of Coupon, such as percent_off=Decimal("10").

    Raises:
        ValueError: If count is below one or start is below one.
    """
    if count < 1 or start < 1:
        raise ValueError("count and start must be at least 1")
    return tuple(Coupon(f"{prefix}{number:0{width}d}", **terms) for number in range(start, start + count))


@dataclass(frozen=True)
class LineItem:
    """One line of an invoice, an order or a credit note.

    sku is empty for items that do not come from a catalog. weight_grams is
    the weight of one unit, used for shipping. Zero means the weight is not known.
    """

    description: str
    unit_price: Decimal
    quantity: int
    tax_category: TaxCategory = TaxCategory.STANDARD
    sku: str = ""
    weight_grams: int = 0

    def __post_init__(self) -> None:
        description = self.description.strip()
        unit_price = to_non_negative(self.unit_price, "unit_price")
        if not description:
            raise ValueError("description must not be empty")
        if isinstance(self.quantity, bool) or not isinstance(self.quantity, int):
            raise TypeError("quantity must be a whole number")
        if self.quantity <= 0:
            raise ValueError("quantity must be positive")
        if isinstance(self.weight_grams, bool) or not isinstance(self.weight_grams, int):
            raise TypeError("weight_grams must be a whole number")
        if self.weight_grams < 0:
            raise ValueError("weight_grams must not be negative")
        object.__setattr__(self, "description", description)
        object.__setattr__(self, "unit_price", unit_price)

    @classmethod
    def from_product(cls, product: Product, quantity: int, unit_price: Decimal | None = None) -> "LineItem":
        """Make a line item for a catalog product.

        The line uses the product's list price unless unit_price is given.
        """
        return cls(
            product.name,
            unit_price=product.unit_price if unit_price is None else unit_price,
            quantity=quantity,
            tax_category=product.tax_category,
            sku=product.sku,
            weight_grams=product.weight_grams,
        )

    def to_dict(self) -> dict[str, object]:
        """Return the line as a dict of plain values: text, whole numbers and amounts as text. from_dict reads it back."""
        return {
            "description": self.description,
            "unit_price": str(self.unit_price),
            "quantity": self.quantity,
            "tax_category": self.tax_category.value,
            "sku": self.sku,
            "weight_grams": self.weight_grams,
        }

    @classmethod
    def from_dict(cls, data: dict[str, object]) -> "LineItem":
        """Make a line from the dict that to_dict gives. Fields may be left out where the constructor has defaults.

        Raises:
            ValueError: If a required field is missing or a value is not valid.
        """
        for field in ("description", "unit_price", "quantity"):
            if field not in data:
                raise ValueError(f"line is missing {field}")
        return cls(
            str(data["description"]),
            Decimal(str(data["unit_price"])),
            _whole_number(data["quantity"], "quantity"),
            parse_category(str(data.get("tax_category", "standard"))),
            str(data.get("sku", "")),
            _whole_number(data.get("weight_grams", 0), "weight_grams"),
        )

    def with_quantity(self, quantity: int) -> "LineItem":
        """Return a copy of the line with another quantity. Credit notes and partial invoices use it."""
        return dataclasses.replace(self, quantity=quantity)

    @property
    def is_free(self) -> bool:
        """True when the line costs nothing, for example a sample."""
        return self.total == 0

    def same_goods(self, other: "LineItem") -> bool:
        """Return True if both lines sell the same thing at the same price, whatever the quantity."""
        return self.with_quantity(1) == other.with_quantity(1)

    def describe(self) -> str:
        """Return the line in one phrase: "3 x Chair at 100.00"."""
        return f"{self.quantity} x {self.description} at {self.unit_price}"

    def split(self, quantity: int) -> tuple["LineItem", "LineItem"]:
        """Split the line into one of the given quantity and one with the rest. Use it to ship or credit part of a line.

        Raises:
            ValueError: If quantity is not between 1 and one less than the quantity of the line.
        """
        if not 0 < quantity < self.quantity:
            raise ValueError(f"cannot split {self.quantity} units at {quantity}")
        return self.with_quantity(quantity), self.with_quantity(self.quantity - quantity)

    def merged_with(self, other: "LineItem") -> "LineItem":
        """Return one line with the units of both lines. Raise ValueError unless they sell the same goods at the same price."""
        if not self.same_goods(other):
            raise ValueError("lines can only be merged when they sell the same goods at the same price")
        return self.with_quantity(self.quantity + other.quantity)

    def with_unit_price(self, unit_price: Decimal) -> "LineItem":
        """Return a copy of the line with another unit price. Price adjustments use it."""
        return dataclasses.replace(self, unit_price=unit_price)

    @property
    def total_weight_grams(self) -> int:
        """Weight of all units of the line."""
        return self.weight_grams * self.quantity

    @property
    def total(self) -> Decimal:
        """Price of the line before document-level discounts and tax, rounded to cents."""
        return round_to_cents(self.unit_price * self.quantity)


def _whole_number(value: object, field: str) -> int:
    if isinstance(value, bool) or not isinstance(value, (int, str)) or (isinstance(value, str) and not value.strip().lstrip("-").isdigit()):
        raise ValueError(f"{field} must be a whole number, got {value!r}")
    return int(value)


class LineList:
    """The ordered lines of one document.

    owner is the kind of document, such as "invoice". It appears in error
    messages.
    """

    def __init__(self, owner: str, line_items: Iterable[LineItem] = ()) -> None:
        self._owner = owner
        self._items: list[LineItem] = list(line_items)

    def add(self, line_item: LineItem) -> None:
        self._items.append(line_item)

    def add_product(
        self, product: Product, quantity: int, price_list: PriceList | None = None, on: date | None = None
    ) -> LineItem:
        """Add a line for a catalog product and return it.

        The line uses the price from price_list if given, else the list price.
        The price list may give a lower price for the quantity and for the day on.
        """
        unit_price = price_list.price_for(product, quantity, on) if price_list is not None else product.unit_price
        line_item = LineItem.from_product(product, quantity, unit_price)
        self.add(line_item)
        return line_item

    def remove(self, line_item: LineItem) -> None:
        """Remove the first line equal to line_item. Raise InvoicingError if there is none."""
        try:
            self._items.remove(line_item)
        except ValueError:
            raise InvoicingError(f"{self._owner} has no line {line_item.description!r}") from None

    def merge_duplicates(self) -> None:
        """Join lines that are equal except for their quantity.

        The merged line takes the place of the first of its lines. Quantities are added.
        """
        merged: dict[LineItem, int] = {}
        for item in self._items:
            key = item.with_quantity(1)
            merged[key] = merged.get(key, 0) + item.quantity
        self._items = [key.with_quantity(quantity) for key, quantity in merged.items()]

    def remove_sku(self, sku: str) -> int:
        """Remove every line of a SKU and return how many lines went. The SKU must be normalized."""
        kept = [item for item in self._items if item.sku != sku]
        removed = len(self._items) - len(kept)
        self._items = kept
        return removed

    def skus(self) -> tuple[str, ...]:
        """Return the SKUs of the lines, each once, in the order they first appear. Lines without a SKU are left out."""
        return tuple(dict.fromkeys(item.sku for item in self._items if item.sku))

    def find(self, sku: str) -> tuple[LineItem, ...]:
        """Return the lines of a SKU in order. The SKU must be normalized."""
        return tuple(item for item in self._items if item.sku == sku)

    def replace(self, old: LineItem, new: LineItem) -> None:
        """Swap the first line equal to old for new, in the same place. Raise InvoicingError if there is none."""
        try:
            position = self._items.index(old)
        except ValueError:
            raise InvoicingError(f"{self._owner} has no line {old.description!r}") from None
        self._items[position] = new

    def largest(self) -> LineItem | None:
        """Return the line with the highest total, the first one on a tie, or None without lines."""
        return max(self._items, key=lambda item: item.total, default=None)

    @property
    def total_weight_grams(self) -> int:
        return sum(item.total_weight_grams for item in self._items)

    @property
    def items(self) -> tuple[LineItem, ...]:
        return tuple(self._items)

    def __len__(self) -> int:
        return len(self._items)

    def quantity_of(self, sku: str) -> int:
        """Return how many units of a SKU the lines hold. The SKU must be normalized."""
        return sum(item.quantity for item in self._items if item.sku == sku)


def subtotals_by_category(line_items: Sequence[LineItem]) -> dict[TaxCategory, Decimal]:
    """Subtotal of each category that has lines, in TaxCategory order."""
    subtotals = {}
    for category in TaxCategory:
        lines = [item for item in line_items if item.tax_category is category]
        if lines:
            subtotals[category] = sum_amounts(item.total for item in lines)
    return subtotals


def lines_subtotal(line_items: Iterable[LineItem]) -> Decimal:
    """Return the sum of the line totals. An empty list gives 0.00."""
    return sum_amounts(item.total for item in line_items)


def quantities_by_sku(line_items: Iterable[LineItem]) -> dict[str, int]:
    """Return the units of each SKU over all lines, in the order the SKUs first appear.

    Lines without a SKU are counted under the empty text.
    """
    quantities: dict[str, int] = {}
    for item in line_items:
        quantities[item.sku] = quantities.get(item.sku, 0) + item.quantity
    return quantities


@dataclass(frozen=True)
class InvoiceTotals:
    """Breakdown of a document's amounts, each rounded to cents."""

    subtotal: Decimal
    tier_discount: Decimal
    coupon_discount: Decimal
    tax_lines: tuple[TaxLine, ...]

    @property
    def discount_total(self) -> Decimal:
        return self.tier_discount + self.coupon_discount

    @property
    def net(self) -> Decimal:
        """Subtotal after all discounts, before tax."""
        return self.subtotal - self.discount_total

    @property
    def tax(self) -> Decimal:
        return sum_amounts(line.tax for line in self.tax_lines)

    @property
    def total(self) -> Decimal:
        """Amount the customer pays."""
        return self.net + self.tax

    @property
    def discount_share(self) -> Decimal:
        """The discounts as a fraction of the subtotal, to four decimals. Zero for a subtotal of zero."""
        if self.subtotal <= 0:
            return ZERO
        return (self.discount_total / self.subtotal).quantize(Decimal("0.0001"))

    @property
    def tax_share(self) -> Decimal:
        """The tax as a fraction of the total, to four decimals. Zero for a total of zero."""
        if self.total <= 0:
            return ZERO
        return (self.tax / self.total).quantize(Decimal("0.0001"))

    @property
    def is_empty(self) -> bool:
        """True when the document has no value at all."""
        return not self.subtotal

    @property
    def effective_tax_rate(self) -> Decimal:
        """The tax as a fraction of the net. It is zero when the net is zero."""
        return effective_rate(self.tax, self.net)


def calculate_totals(
    line_items: Sequence[LineItem],
    customer: Customer | None,
    coupon: Coupon | None,
    tax_table: TaxTable,
    on: date | None = None,
) -> InvoiceTotals:
    """Return the totals of a list of lines for a customer.

    on is the day of the document. It picks the rates that were in force that
    day. None takes the rates the tax table was built with.

    Raise UnknownJurisdictionError if the customer is taxed and the table has
    no rates for the customer's address.
    """
    subtotal = lines_subtotal(line_items)
    tier_amount = tier_discount(subtotal, customer)
    coupon_amount = coupon.discount_for(subtotal - tier_amount) if coupon else ZERO
    net = subtotal - tier_amount - coupon_amount
    rates = tax_rates_for(customer, tax_table, on)
    lines = _tax_lines_for(line_items, net, rates)
    return InvoiceTotals(subtotal, tier_amount, coupon_amount, lines)


def net_by_category(line_items: Sequence[LineItem], totals: InvoiceTotals) -> dict[TaxCategory, Decimal]:
    """Return the net of a document split over its tax categories, in TaxCategory order.

    Reports use it to show revenue by category. It uses the same split as the tax.
    """
    amounts = split_net(subtotals_by_category(line_items), totals.net)
    return {category: amounts[category] for category in TaxCategory if category in amounts}


def _tax_lines_for(line_items: Sequence[LineItem], net: Decimal, rates: TaxRates | None) -> tuple[TaxLine, ...]:
    if rates is None:
        return ()
    return tax_lines(subtotals_by_category(line_items), net, rates)


@dataclass(frozen=True)
class LineNet:
    """What one line is worth after its share of the document discounts, before tax."""

    line: LineItem
    discount: Decimal
    net: Decimal


@dataclass(frozen=True)
class TotalsDifference:
    """How the totals of one document differ from the totals of another. Positive means the second is higher."""

    subtotal: Decimal
    discount_total: Decimal
    tax: Decimal
    total: Decimal


def net_lines(line_items: Sequence[LineItem], totals: InvoiceTotals) -> tuple[LineNet, ...]:
    """Share the discounts of a document over its lines, in proportion to the line totals.

    The shares are in whole cents and add up to the discount of the
    document, so the nets of all lines add up to the net of the document.
    Documents without any line value share nothing.
    """
    if not line_items:
        return ()
    weights = [item.total for item in line_items]
    if not any(weights) or not totals.discount_total:
        return tuple(LineNet(item, ZERO, item.total) for item in line_items)
    discounts = allocate_amount(totals.discount_total, weights)
    return tuple(LineNet(item, discount, item.total - discount) for item, discount in zip(line_items, discounts))


def compare_totals(before: InvoiceTotals, after: InvoiceTotals) -> TotalsDifference:
    """Return the differences of two sets of totals, after less before.

    A quote that turns into an order, or an order that turns into invoices,
    uses it to show what changed.
    """
    return TotalsDifference(
        after.subtotal - before.subtotal,
        after.discount_total - before.discount_total,
        after.tax - before.tax,
        after.total - before.total,
    )


def calculation_steps(totals: InvoiceTotals, customer: Customer | None = None, coupon: Coupon | None = None) -> tuple[str, ...]:
    """Explain how a document total came about, one step per line, in the order of the calculation.

    Support staff use it to answer "how did you get this amount". The steps
    are the subtotal, the tier discount, the coupon, the tax lines and the
    total. Steps that changed nothing are left out.
    """
    steps = [f"Subtotal of the lines: {format_amount(totals.subtotal)}"]
    if totals.tier_discount:
        who = f"{customer.tier.value} tier" if customer is not None else "tier"
        steps.append(f"Less {who} discount: {format_amount(totals.tier_discount)}")
    if totals.coupon_discount:
        name = f"coupon {coupon.code}" if coupon is not None else "coupon"
        steps.append(f"Less {name}: {format_amount(totals.coupon_discount)}")
    steps.append(f"Net after discounts: {format_amount(totals.net)}")
    for line in totals.tax_lines:
        steps.append(
            f"Plus {line.category.value} tax {format_percent(line.rate)} on {format_amount(line.taxable_amount)}: {format_amount(line.tax)}"
        )
    steps.append(f"Total: {format_amount(totals.total)}")
    return tuple(steps)


def totals_to_dict(totals: InvoiceTotals) -> dict[str, object]:
    """Return totals as a dict of amounts as text, with the tax lines as a list of dicts."""
    return {
        "subtotal": str(totals.subtotal),
        "tier_discount": str(totals.tier_discount),
        "coupon_discount": str(totals.coupon_discount),
        "net": str(totals.net),
        "tax_lines": [
            {
                "category": line.category.value,
                "rate": str(line.rate),
                "taxable_amount": str(line.taxable_amount),
                "tax": str(line.tax),
            }
            for line in totals.tax_lines
        ],
        "tax": str(totals.tax),
        "total": str(totals.total),
    }


def tax_by_category(totals: InvoiceTotals) -> dict[TaxCategory, Decimal]:
    """Return the tax of each category of a document, in the order of its tax lines."""
    return {line.category: line.tax for line in totals.tax_lines}


def calculate_totals_from_gross(
    line_items: Sequence[LineItem],
    customer: Customer | None,
    coupon: Coupon | None,
    tax_table: TaxTable,
    on: date | None = None,
) -> InvoiceTotals:
    """Return the totals of lines whose unit prices include tax.

    Shops that show prices with tax use it. Each unit price is turned into a
    net price at the rate of the line's tax category, rounded to cents, and
    the lines then go through calculate_totals. A document without tax, such
    as one for a tax exempt customer, keeps the prices as they are.
    The tax on the result can differ from the tax inside the gross prices by a cent, because the tax
    is worked out again on the whole document.
    """
    rates = tax_rates_for(customer, tax_table, on)
    if rates is None:
        return calculate_totals(line_items, customer, coupon, tax_table, on)
    net_lines_ = [item.with_unit_price(net_from_gross(item.unit_price, rates.rate_for(item.tax_category))) for item in line_items]
    return calculate_totals(net_lines_, customer, coupon, tax_table, on)


DESCRIPTION_WIDTH = 20


QUANTITY_WIDTH = 12


LABEL_WIDTH = 32


AMOUNT_WIDTH = 12


ELLIPSIS = "..."


def join_sections(sections: Iterable[list[str]]) -> str:
    """Join sections of lines: one line break inside a section, a blank line between sections.

    Empty sections are dropped.
    """
    return "\n\n".join("\n".join(section) for section in sections if section)


def bill_to(customer: Customer) -> str:
    """Return the "Bill to" line of a document."""
    return f"Bill to: {customer.name} ({customer.customer_id}), {customer.address.code}"


def item_row(item: LineItem) -> str:
    """Return one line item as a row: description, quantity times unit price, line total."""
    description = shorten(item.description, DESCRIPTION_WIDTH - 1)
    quantity = f"{item.quantity} x {format_amount(item.unit_price)}"
    return f"{description:<{DESCRIPTION_WIDTH}}{quantity:>{QUANTITY_WIDTH}}{format_amount(item.total):>{AMOUNT_WIDTH}}"


def summary_row(label: str, amount: Decimal) -> str:
    """Return a label on the left and an amount on the right."""
    return f"{label:<{LABEL_WIDTH}}{format_amount(amount):>{AMOUNT_WIDTH}}"


def summary_rows(
    totals: InvoiceTotals, customer: Customer | None, coupon: Coupon | None, tax_table: TaxTable | None = None
) -> list[str]:
    """Return the totals block: subtotal, discounts, tax and total."""
    rows = [summary_row("Subtotal", totals.subtotal)]
    if totals.tier_discount:
        rate = format_percent(tier_discount_rate(customer))
        rows.append(summary_row(f"{customer.tier.value.capitalize()} tier discount ({rate})", -totals.tier_discount))
    if totals.coupon_discount:
        rows.append(summary_row(f"Coupon {coupon.code}", -totals.coupon_discount))
    if customer is not None and customer.tax_exempt:
        rows.append("Tax exempt")
    elif tax_table is not None and tax_treatment(customer, tax_table) is TaxTreatment.REVERSE_CHARGE:
        rows.append("Reverse charge")
    rows.extend(_tax_row(line) for line in totals.tax_lines)
    rows.append(summary_row("Total", totals.total))
    return rows


def _tax_row(line: TaxLine) -> str:
    return summary_row(line.label(), line.tax)


def shorten(text: str, width: int) -> str:
    """Cut text to width characters. A cut text ends in an ellipsis."""
    if len(text) <= width:
        return text
    return text[: width - len(ELLIPSIS)] + ELLIPSIS


DAY_WIDTH = 11


KIND_WIDTH = 13


REFERENCE_WIDTH = 14


REPORT_NAME_WIDTH = 16


REPORT_AMOUNT_WIDTH = 11


def entry_row(day: date, kind: str, reference: str, amount: Decimal, balance: Decimal) -> str:
    """Return one account entry: day, kind, reference, amount and running balance."""
    return (
        f"{day.isoformat():<{DAY_WIDTH}}{kind:<{KIND_WIDTH}}{truncate_middle(reference, REFERENCE_WIDTH - 1):<{REFERENCE_WIDTH}}"
        f"{format_amount(amount):>{AMOUNT_WIDTH}}{format_amount(balance):>{AMOUNT_WIDTH}}"
    )


def open_item_row(invoice_number: str, due: date, amount: Decimal) -> str:
    """Return one open invoice: number, due date and the amount still to pay."""
    return f"{truncate_middle(invoice_number, DESCRIPTION_WIDTH - 1):<{DESCRIPTION_WIDTH}}{'due ' + due.isoformat():<16}{format_amount(amount):>{AMOUNT_WIDTH}}"


def report_row(name: str, amounts: Iterable[Decimal]) -> str:
    """Return a report row: a name on the left and amounts in narrow columns."""
    cells = "".join(f"{format_amount(amount):>{REPORT_AMOUNT_WIDTH}}" for amount in amounts)
    return f"{shorten(name, REPORT_NAME_WIDTH - 1):<{REPORT_NAME_WIDTH}}{cells}"


def report_header(name_label: str, labels: Iterable[str]) -> str:
    """Return the header row that goes with report_row."""
    cells = "".join(f"{label:>{REPORT_AMOUNT_WIDTH}}" for label in labels)
    return f"{name_label:<{REPORT_NAME_WIDTH}}{cells}"


TEXT_WIDTH = 62


RULE_CHARACTER = "-"


def rule(width: int = TEXT_WIDTH) -> str:
    """Return a horizontal line of the given width."""
    return RULE_CHARACTER * width


def centered(text: str, width: int = TEXT_WIDTH) -> str:
    """Return the text centered in a line of the given width, without trailing spaces."""
    return text.center(width).rstrip()


def wrap(text: str, width: int = TEXT_WIDTH, indent: str = "") -> list[str]:
    """Break text into lines of at most width characters, at spaces.

    A word longer than the width gets a line of its own and is not cut. Runs of
    whitespace count as one space. Each line starts with the indent, which
    counts against the width. Empty text gives no lines.
    """
    room = max(width - len(indent), 1)
    lines: list[str] = []
    current = ""
    for word in text.split():
        candidate = f"{current} {word}" if current else word
        if len(candidate) <= room or not current:
            current = candidate
        else:
            lines.append(indent + current)
            current = word
    if current:
        lines.append(indent + current)
    return lines


def text_table(headers: list[str], rows: list[list[str]], right_aligned: set[int] | None = None) -> list[str]:
    """Return a table as lines: a header, a rule and the rows.

    Each column is as wide as its widest cell. Columns listed in
    right_aligned have their cells on the right, which suits amounts. Cells
    of a row that has too few cells stay empty.
    """
    right_aligned = right_aligned or set()
    widths = [max([len(header)] + [len(row[index]) for row in rows if index < len(row)]) for index, header in enumerate(headers)]

    def line(cells: list[str]) -> str:
        padded = [
            (cells[index] if index < len(cells) else "").rjust(width) if index in right_aligned else (cells[index] if index < len(cells) else "").ljust(width)
            for index, width in enumerate(widths)
        ]
        return "  ".join(padded).rstrip()

    return [line(headers), RULE_CHARACTER * len(line(headers)), *(line(row) for row in rows)]


def key_value_rows(pairs: list[tuple[str, str]]) -> list[str]:
    """Return label and value pairs as lines with the values lined up in one column."""
    width = max((len(label) for label, _ in pairs), default=0)
    return [f"{label + ':':<{width + 2}}{value}" for label, value in pairs]


def signed(amount: Decimal) -> str:
    """Format an amount with a plus sign for gains, a minus sign for losses, and none for zero."""
    text = format_amount(amount)
    return f"+{text}" if amount > 0 else text


def plural(count: int, singular: str, plural_form: str | None = None) -> str:
    """Return the count with its noun: "1 day", "2 days"."""
    noun = singular if count == 1 else (plural_form or singular + "s")
    return f"{count} {noun}"


BAR_FULL = "#"


BAR_EMPTY = "."


def bar(fraction: Decimal, width: int = 20) -> str:
    """Return a text bar for a fraction from 0 to 1: "#####..........". Values outside 0 to 1 are cut to it."""
    clamped = min(max(fraction, Decimal("0")), Decimal("1"))
    filled = int((clamped * width).to_integral_value(rounding="ROUND_HALF_UP"))
    return BAR_FULL * filled + BAR_EMPTY * (width - filled)


def bar_chart(items: list[tuple[str, Decimal]], width: int = 20) -> list[str]:
    """Return one line per item: a label, a bar scaled to the largest value, and the amount.

    Negative values and values of zero get an empty bar. When no value is
    above zero, every bar is empty.
    """
    if not items:
        return []
    label_width = max(len(label) for label, _ in items)
    largest = max((value for _, value in items), default=Decimal("0"))
    lines = []
    for label, value in items:
        fraction = value / largest if largest > 0 and value > 0 else Decimal("0")
        lines.append(f"{label:<{label_width}} {bar(fraction, width)} {format_amount(value):>12}")
    return lines


def indent(lines: Iterable[str], prefix: str = "  ") -> list[str]:
    """Return lines with a prefix in front of each. Empty lines stay empty."""
    return [f"{prefix}{line}" if line else line for line in lines]


def truncate_middle(text: str, width: int) -> str:
    """Cut text to width characters by dropping the middle and putting an ellipsis there. Short text stays as it is.

    It keeps both ends of long numbers and codes readable: "INV-2026-000123" at 11 becomes "INV-...0123".
    A width too small for an ellipsis cuts the end instead.
    """
    if len(text) <= width:
        return text
    if width <= len(ELLIPSIS) + 1:
        return text[:width]
    keep = width - len(ELLIPSIS)
    head = (keep + 1) // 2
    return text[:head] + ELLIPSIS + text[len(text) - (keep - head):]


def two_columns(left: list[str], right: list[str], gap: int = 4) -> list[str]:
    """Put two blocks of lines side by side. The left block is padded to its widest line.

    The shorter block gets empty lines at the end.
    """
    width = max((len(line) for line in left), default=0)
    rows = max(len(left), len(right))
    padded_left = left + [""] * (rows - len(left))
    padded_right = right + [""] * (rows - len(right))
    return [f"{a:<{width}}{' ' * gap}{b}".rstrip() for a, b in zip(padded_left, padded_right)]


SHIPPING_SKU = "SHIPPING"
