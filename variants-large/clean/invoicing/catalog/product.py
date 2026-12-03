"""Products the business sells."""

from dataclasses import dataclass
from decimal import Decimal

from invoicing.catalog.sku import normalize_sku
from invoicing.core.money import to_non_negative
from invoicing.tax.category import TaxCategory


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
        unit_price = to_non_negative(self.unit_price, "unit_price")
        if not sku:
            raise ValueError("sku must not be empty")
        if not name:
            raise ValueError("name must not be empty")
        object.__setattr__(self, "sku", sku)
        object.__setattr__(self, "name", name)
        object.__setattr__(self, "unit_price", unit_price)
