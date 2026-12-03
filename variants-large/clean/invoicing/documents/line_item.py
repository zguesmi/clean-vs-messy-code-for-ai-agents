"""Line items: one product or service, its price, and how many were sold."""

from dataclasses import dataclass
from decimal import Decimal

from invoicing.catalog.product import Product
from invoicing.core.money import round_to_cents, to_non_negative
from invoicing.tax.category import TaxCategory


@dataclass(frozen=True)
class LineItem:
    """One line of an invoice, an order or a credit note.

    sku is empty for items that do not come from a catalog.
    """

    description: str
    unit_price: Decimal
    quantity: int
    tax_category: TaxCategory = TaxCategory.STANDARD
    sku: str = ""

    def __post_init__(self) -> None:
        description = self.description.strip()
        unit_price = to_non_negative(self.unit_price, "unit_price")
        if not description:
            raise ValueError("description must not be empty")
        if isinstance(self.quantity, bool) or not isinstance(self.quantity, int):
            raise TypeError("quantity must be a whole number")
        if self.quantity <= 0:
            raise ValueError("quantity must be positive")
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

    def with_quantity(self, quantity: int) -> "LineItem":
        """Return a copy of the line with another quantity. Credit notes and partial invoices use it."""
        return LineItem(self.description, self.unit_price, quantity, self.tax_category, self.sku)

    @property
    def total(self) -> Decimal:
        """Price of the line before document-level discounts and tax, rounded to cents."""
        return round_to_cents(self.unit_price * self.quantity)
