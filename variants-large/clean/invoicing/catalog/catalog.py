"""The catalog: products and bundles by SKU."""

from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from datetime import date
from decimal import Decimal

from invoicing.catalog.bundles import Bundle
from invoicing.catalog.product import Product
from invoicing.catalog.sku import normalize_sku, sku_prefix
from invoicing.core.errors import DuplicateProductError, InvoicingError, UnknownProductError
from invoicing.core.money import average_amount, parse_amount, to_non_negative
from invoicing.tax.category import TaxCategory, parse_category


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
