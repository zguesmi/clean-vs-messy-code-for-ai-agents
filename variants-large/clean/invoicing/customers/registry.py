"""The registry of customers a business serves."""

from collections.abc import Iterable, Iterator, Mapping
from dataclasses import dataclass
from decimal import Decimal

from invoicing.core.errors import InvoicingError
from invoicing.core.money import parse_amount
from invoicing.customers.address import Address
from invoicing.customers.customer import Customer, CustomerTier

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
