"""The catalog: products and bundles by SKU."""

from collections.abc import Iterable
from dataclasses import dataclass
from datetime import date
from decimal import Decimal

from invoicing.catalog.bundles import Bundle
from invoicing.catalog.product import Product
from invoicing.catalog.sku import normalize_sku, sku_prefix
from invoicing.core.errors import DuplicateProductError, UnknownProductError
from invoicing.core.money import to_non_negative
from invoicing.tax.category import TaxCategory


@dataclass(frozen=True)
class PriceChange:
    """A new list price that takes effect on a day."""

    sku: str
    unit_price: Decimal
    effective_from: date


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

    def in_category(self, category: TaxCategory) -> tuple[Product, ...]:
        """Return the products of one tax category, in catalog order."""
        return tuple(product for product in self._products.values() if product.tax_category is category)

    def family(self, prefix: str) -> tuple[Product, ...]:
        """Return the products whose SKU starts with the prefix and a hyphen, such as NB for NB-01."""
        wanted = sku_prefix(prefix)
        return tuple(product for product in self._products.values() if sku_prefix(product.sku) == wanted)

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
