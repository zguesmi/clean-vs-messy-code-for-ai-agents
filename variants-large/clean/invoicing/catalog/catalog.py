"""The catalog: products and bundles by SKU."""

from collections.abc import Iterable

from invoicing.catalog.bundles import Bundle
from invoicing.catalog.product import Product
from invoicing.catalog.sku import normalize_sku
from invoicing.core.errors import DuplicateProductError, UnknownProductError


class Catalog:
    """Products by SKU, in the order they were added.

    A bundle is a product too: after add_bundle, get(bundle.sku) returns the
    bundle as a product, and bundle(bundle.sku) returns the bundle itself.
    """

    def __init__(self, products: Iterable[Product] = ()) -> None:
        self._products: dict[str, Product] = {}
        self._bundles: dict[str, Bundle] = {}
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

    def get(self, sku: str) -> Product:
        """Return the product with this SKU, or raise UnknownProductError."""
        try:
            return self._products[normalize_sku(sku)]
        except KeyError:
            raise UnknownProductError(f"no product with SKU {sku.strip()}") from None

    def bundle(self, sku: str) -> Bundle:
        """Return the bundle with this SKU, or raise UnknownProductError."""
        try:
            return self._bundles[normalize_sku(sku)]
        except KeyError:
            raise UnknownProductError(f"no bundle with SKU {sku.strip()}") from None

    @property
    def products(self) -> tuple[Product, ...]:
        return tuple(self._products.values())

    @property
    def bundles(self) -> tuple[Bundle, ...]:
        return tuple(self._bundles.values())

    def __contains__(self, sku: object) -> bool:
        return isinstance(sku, str) and normalize_sku(sku) in self._products

    def __len__(self) -> int:
        return len(self._products)
