"""Products and the catalog that holds them."""

from collections.abc import Iterable
from dataclasses import dataclass
from decimal import Decimal

from invoicing.errors import DuplicateProductError, UnknownProductError
from invoicing.money import to_decimal
from invoicing.tax import TaxCategory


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
        sku = normalize_sku(self.sku)
        name = self.name.strip()
        unit_price = to_decimal(self.unit_price, "unit_price")
        if not sku:
            raise ValueError("sku must not be empty")
        if not name:
            raise ValueError("name must not be empty")
        if unit_price < 0:
            raise ValueError("unit_price must not be negative")
        object.__setattr__(self, "sku", sku)
        object.__setattr__(self, "name", name)
        object.__setattr__(self, "unit_price", unit_price)


class Catalog:
    """Products by SKU, in the order they were added. Lookups match SKUs with sku_key."""

    def __init__(self, products: Iterable[Product] = ()) -> None:
        self._products: dict[str, Product] = {}
        for product in products:
            self.add(product)

    def add(self, product: Product) -> None:
        """Add a product. Raise DuplicateProductError if the SKU is taken."""
        key = sku_key(product.sku)
        if key in self._products:
            raise DuplicateProductError(f"catalog already has a product with SKU {product.sku}")
        self._products[key] = product

    def get(self, sku: str) -> Product:
        """Return the product with this SKU, or raise UnknownProductError."""
        try:
            return self._products[sku_key(sku)]
        except KeyError:
            raise UnknownProductError(f"no product with SKU {sku.strip()}") from None

    @property
    def products(self) -> tuple[Product, ...]:
        return tuple(self._products.values())

    def __contains__(self, sku: object) -> bool:
        return isinstance(sku, str) and sku_key(sku) in self._products

    def __len__(self) -> int:
        return len(self._products)


def normalize_sku(sku: str) -> str:
    """Return the SKU as stored: trimmed and in upper case."""
    return sku.strip().upper()


def sku_key(sku: str) -> str:
    """Return the key two SKUs must share to name the same product.

    The key ignores case, spaces and dashes, so "nb 01" and "NB-01" match.
    """
    return normalize_sku(sku).replace(" ", "").replace("-", "")
