"""Products the business sells."""

import dataclasses
from dataclasses import dataclass
from decimal import Decimal

from invoicing.catalog.sku import normalize_sku
from invoicing.core.money import to_non_negative
from invoicing.tax.category import TaxCategory


@dataclass(frozen=True)
class Product:
    """Something the business sells, with its list price.

    The SKU is stored in upper case, so lookups ignore case.

    weight_grams is the weight of one unit, used for shipping. Zero means the
    weight is not known. A product that is not active is no longer sold.
    Orders take at least min_order_quantity units, and a multiple of
    order_multiple units, such as boxes of six.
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

    def with_price(self, unit_price: Decimal) -> "Product":
        """Return a copy of the product with another list price."""
        return dataclasses.replace(self, unit_price=unit_price)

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
