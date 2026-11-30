"""Line items: one product or service, its price, and how many were sold."""

from dataclasses import dataclass
from decimal import Decimal

from invoicing.catalog import Product
from invoicing.money import round_to_cents, to_decimal
from invoicing.tax import TaxCategory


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
        description = self.description.strip()
        unit_price = to_decimal(self.unit_price, "unit_price")
        if not description:
            raise ValueError("description must not be empty")
        if isinstance(self.quantity, bool) or not isinstance(self.quantity, int):
            raise TypeError("quantity must be a whole number")
        if self.quantity <= 0:
            raise ValueError("quantity must be positive")
        if unit_price < 0:
            raise ValueError("unit_price must not be negative")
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
        )

    @property
    def total(self) -> Decimal:
        """Price of the line before invoice-level discounts and tax, rounded to cents."""
        return round_to_cents(self.unit_price * self.quantity)
