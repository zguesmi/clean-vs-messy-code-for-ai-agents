from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from enum import Enum

from invoicing.utils import HUNDRED, ZERO, dec, rnd

# Lines with at least BULK_QUANTITY units get BULK_DISCOUNT_RATE off.
BULK_QUANTITY = 10
BULK_DISCOUNT_RATE = Decimal("0.10")


class InvoicingError(ValueError):
    """Base class for every error this library raises on purpose."""


class UnknownProductError(InvoicingError, KeyError):
    """A catalog has no product with the requested SKU."""

    def __str__(self) -> str:
        # KeyError quotes its message; show it plainly like other errors.
        return str(self.args[0]) if self.args else ""


class DuplicateProductError(InvoicingError):
    """A catalog already has a product with the same SKU."""


class UnknownJurisdictionError(InvoicingError):
    """The tax table has no rates for a customer's address."""


class CouponError(InvoicingError):
    """A coupon cannot be applied to an invoice."""


class CustomerTier(Enum):
    """Loyalty tier. The tier sets the customer's discount and payment terms."""

    STANDARD = "standard"
    SILVER = "silver"
    GOLD = "gold"


class TaxCategory(Enum):
    """How a product is taxed.

    STANDARD and REDUCED use the rates of the customer's jurisdiction.
    ZERO is never taxed, whatever the jurisdiction.
    """

    STANDARD = "standard"
    REDUCED = "reduced"
    ZERO = "zero"


@dataclass(frozen=True)
class Address:
    """Billing address, reduced to what tax rules need.

    country is a two-letter country code such as "DE" or "US". region is an
    optional state or province code such as "CA". Both are stored in upper case.
    """

    country: str
    region: str = ""

    def __post_init__(self) -> None:
        c = self.country.strip().upper()
        if len(c) != 2 or not c.isalpha():
            raise ValueError(f"country must be a two-letter code, got {self.country!r}")
        object.__setattr__(self, "country", c)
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
        cid = self.customer_id.strip()
        n = self.name.strip()
        if not cid:
            raise ValueError("customer_id must not be empty")
        if not n:
            raise ValueError("name must not be empty")
        object.__setattr__(self, "customer_id", cid)
        object.__setattr__(self, "name", n)


def get_discount(c):
    if c is None:
        return ZERO
    if c.tier == CustomerTier.GOLD:
        return Decimal("0.10")
    if c.tier == CustomerTier.SILVER:
        return Decimal("0.05")
    return ZERO


@dataclass(frozen=True)
class TaxRates:
    """Tax rates of one jurisdiction, as fractions: Decimal("0.19") is 19%."""

    standard: Decimal
    reduced: Decimal

    def __post_init__(self) -> None:
        for f in ("standard", "reduced"):
            r = dec(getattr(self, f), f)
            if not ZERO <= r <= Decimal("1"):
                raise ValueError(f"{f} rate must be between 0 and 1, got {r}")
            object.__setattr__(self, f, r)

    def rate_for(self, category: TaxCategory) -> Decimal:
        """Return the rate that applies to goods of the given category."""
        if category is TaxCategory.STANDARD:
            return self.standard
        if category is TaxCategory.REDUCED:
            return self.reduced
        return ZERO


class TaxTable:
    """Tax rates by jurisdiction.

    Keys are a country code ("DE") or a country and region code joined by a
    hyphen ("US-CA"). Region rates win over country rates.
    """

    def __init__(self, rates_by_jurisdiction: Mapping[str, TaxRates]) -> None:
        self._data = {}
        for k, v in rates_by_jurisdiction.items():
            self._data[k.strip().upper()] = v

    def rates_for(self, address: Address) -> TaxRates:
        """Return the rates for an address, or raise UnknownJurisdictionError."""
        if address.region:
            k = address.country + "-" + address.region
            if k in self._data:
                return self._data[k]
        if address.country in self._data:
            return self._data[address.country]
        raise UnknownJurisdictionError(f"no tax rates for {address.country} {address.region}".strip())

    def covers(self, address: Address) -> bool:
        """Return True if the table has rates for the address."""
        if address.region and f"{address.country}-{address.region}" in self._data:
            return True
        return address.country in self._data

    def _add(self, key, rates):
        self._data[key.strip().upper()] = rates


# Example rates for the jurisdictions the library ships with. They are sample
# figures for this library, not tax advice.
DEFAULT_TAX_TABLE = TaxTable(
    {
        "DE": TaxRates(standard=Decimal("0.19"), reduced=Decimal("0.07")),
        "FR": TaxRates(standard=Decimal("0.20"), reduced=Decimal("0.055")),
        "GB": TaxRates(standard=Decimal("0.20"), reduced=Decimal("0.05")),
        "NL": TaxRates(standard=Decimal("0.21"), reduced=Decimal("0.09")),
        "US-CA": TaxRates(standard=Decimal("0.0725"), reduced=Decimal("0")),
        "US-NY": TaxRates(standard=Decimal("0.04"), reduced=Decimal("0")),
        "US-OR": TaxRates(standard=Decimal("0"), reduced=Decimal("0")),
    }
)

EU_COUNTRIES = ("DE", "FR", "NL")


def calc_tax(amount, address, category, table=DEFAULT_TAX_TABLE):
    rates = table.rates_for(address)
    if category is TaxCategory.STANDARD:
        r = rates.standard
    elif category is TaxCategory.REDUCED:
        r = rates.reduced
    else:
        r = ZERO
    return rnd(amount * r)


@dataclass(frozen=True)
class Product:
    """Something the business sells, with its list price.

    The SKU is stored in upper case, so lookups ignore case.
    """

    sku: str
    name: str
    unit_price: Decimal
    tax_category: TaxCategory = TaxCategory.STANDARD

    def __post_init__(self) -> None:
        s = self.sku.strip().upper()
        n = self.name.strip()
        p = dec(self.unit_price, "unit_price")
        if not s:
            raise ValueError("sku must not be empty")
        if not n:
            raise ValueError("name must not be empty")
        if p < 0:
            raise ValueError("unit_price must not be negative")
        object.__setattr__(self, "sku", s)
        object.__setattr__(self, "name", n)
        object.__setattr__(self, "unit_price", p)


class Catalog:
    """Products by SKU, in the order they were added."""

    def __init__(self, products: Iterable[Product] = ()) -> None:
        self._items = {}
        for p in products:
            self.add(p)

    def add(self, product: Product) -> None:
        """Add a product. Raise DuplicateProductError if the SKU is taken."""
        if product.sku in self._items:
            raise DuplicateProductError(f"catalog already has a product with SKU {product.sku}")
        self._items[product.sku] = product

    def get(self, sku: str) -> Product:
        """Return the product with this SKU, or raise UnknownProductError."""
        try:
            return self._items[sku.strip().upper()]
        except KeyError:
            raise UnknownProductError(f"no product with SKU {sku.strip()}") from None

    @property
    def products(self) -> tuple[Product, ...]:
        return tuple(self._items.values())

    def __contains__(self, sku: object) -> bool:
        if not isinstance(sku, str):
            return False
        return sku.strip().upper() in self._items

    def __len__(self) -> int:
        return len(self._items)


class PriceList:
    """Contract prices by SKU, agreed with one customer.

    A contract price only ever lowers the price: when it is above the list
    price, the list price applies.
    """

    def __init__(self, prices_by_sku: Mapping[str, Decimal] | None = None) -> None:
        self._prices = {}
        if prices_by_sku:
            for k, v in prices_by_sku.items():
                v = dec(v, f"price of {k}")
                if v < 0:
                    raise ValueError(f"price of {k} must not be negative")
                k2 = k.strip().upper()
                if k2 in self._prices:
                    raise ValueError(f"price list has two prices for SKU {k2}")
                self._prices[k2] = v

    def price_for(self, product: Product) -> Decimal:
        """Return the unit price this customer pays for the product."""
        p = self._prices.get(product.sku)
        if p is not None and p <= product.unit_price:
            return p
        return product.unit_price


@dataclass(frozen=True)
class LineItem:
    """One line of an invoice.

    sku is empty for items that do not come from a catalog.
    """

    description: str
    unit_price: Decimal
    quantity: int
    tax_category: TaxCategory = TaxCategory.STANDARD
    sku: str = ""

    def __post_init__(self) -> None:
        d = self.description.strip()
        p = dec(self.unit_price, "unit_price")
        if not d:
            raise ValueError("description must not be empty")
        if isinstance(self.quantity, bool) or not isinstance(self.quantity, int):
            raise TypeError("quantity must be a whole number")
        if self.quantity <= 0:
            raise ValueError("quantity must be positive")
        if p < 0:
            raise ValueError("unit_price must not be negative")
        object.__setattr__(self, "description", d)
        object.__setattr__(self, "unit_price", p)

    @classmethod
    def from_product(cls, product: Product, quantity: int, unit_price: Decimal | None = None) -> "LineItem":
        """Make a line item for a catalog product.

        The line uses the product's list price unless unit_price is given.
        """
        p = unit_price
        if p is None:
            p = product.unit_price
        return cls(product.name, unit_price=p, quantity=quantity, tax_category=product.tax_category, sku=product.sku)

    @property
    def total(self) -> Decimal:
        """Price of the line before invoice-level discounts and tax, rounded to cents.

        Bulk lines get the bulk discount.
        """
        gross = self.unit_price * self.quantity
        if self.quantity >= BULK_QUANTITY:
            return rnd(gross * (1 - BULK_DISCOUNT_RATE))
        return rnd(gross)


@dataclass(frozen=True)
class Coupon:
    """A promotion code that takes money off an invoice.

    A coupon takes off either a percentage, percent_off, or a fixed amount,
    amount_off. percent_off is above 0 and at most 100. It gives nothing when the amount it applies to is below
    minimum_subtotal. It is valid up to and including expires_on, if set.
    """

    code: str
    percent_off: Decimal | None = None
    amount_off: Decimal | None = None
    minimum_subtotal: Decimal = ZERO
    expires_on: date | None = None

    def __post_init__(self) -> None:
        c = self.code.strip().upper()
        if not c:
            raise ValueError("code must not be empty")
        if (self.percent_off is None) == (self.amount_off is None):
            raise ValueError("a coupon needs exactly one of percent_off and amount_off")
        if self.percent_off is not None:
            x = dec(self.percent_off, "percent_off")
            if not ZERO < x <= HUNDRED:
                raise ValueError("percent_off must be above 0 and at most 100")
            object.__setattr__(self, "percent_off", x)
        if self.amount_off is not None:
            x = dec(self.amount_off, "amount_off")
            if x <= 0:
                raise ValueError("amount_off must be positive")
            object.__setattr__(self, "amount_off", x)
        m = dec(self.minimum_subtotal, "minimum_subtotal")
        if m < 0:
            raise ValueError("minimum_subtotal must not be negative")
        object.__setattr__(self, "code", c)
        object.__setattr__(self, "minimum_subtotal", m)

    def is_expired_on(self, day: date) -> bool:
        if self.expires_on is None:
            return False
        return day > self.expires_on

    def discount_for(self, amount: Decimal) -> Decimal:
        """Return how much the coupon takes off amount, rounded to cents.

        The discount is never more than amount itself.
        """
        if amount < self.minimum_subtotal:
            return ZERO
        if self.percent_off is not None:
            return rnd(amount * self.percent_off / HUNDRED)
        if self.amount_off > amount:
            return rnd(amount)
        return rnd(self.amount_off)


@dataclass(frozen=True)
class TaxLine:
    """Tax charged on the goods of one tax category."""

    category: TaxCategory
    rate: Decimal
    taxable_amount: Decimal
    tax: Decimal


@dataclass(frozen=True)
class InvoiceTotals:
    """Breakdown of an invoice's amounts, each rounded to cents."""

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
        return self.subtotal - self.tier_discount - self.coupon_discount

    @property
    def tax(self) -> Decimal:
        t = ZERO
        for x in self.tax_lines:
            t += x.tax
        return t

    @property
    def total(self) -> Decimal:
        """Amount the customer pays."""
        return self.subtotal - self.tier_discount - self.coupon_discount + self.tax
