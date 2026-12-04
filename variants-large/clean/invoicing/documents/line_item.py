"""Line items: one product or service, its price, and how many were sold."""

import dataclasses
from dataclasses import dataclass
from decimal import Decimal

from invoicing.catalog.product import Product
from invoicing.core.money import round_to_cents, to_non_negative
from invoicing.tax.category import TaxCategory


@dataclass(frozen=True)
class LineItem:
    """One line of an invoice, an order or a credit note.

    sku is empty for items that do not come from a catalog. weight_grams is
    the weight of one unit, used for shipping. Zero means the weight is not known.
    """

    description: str
    unit_price: Decimal
    quantity: int
    tax_category: TaxCategory = TaxCategory.STANDARD
    sku: str = ""
    weight_grams: int = 0

    def __post_init__(self) -> None:
        description = self.description.strip()
        unit_price = to_non_negative(self.unit_price, "unit_price")
        if not description:
            raise ValueError("description must not be empty")
        if isinstance(self.quantity, bool) or not isinstance(self.quantity, int):
            raise TypeError("quantity must be a whole number")
        if self.quantity <= 0:
            raise ValueError("quantity must be positive")
        if isinstance(self.weight_grams, bool) or not isinstance(self.weight_grams, int):
            raise TypeError("weight_grams must be a whole number")
        if self.weight_grams < 0:
            raise ValueError("weight_grams must not be negative")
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
            weight_grams=product.weight_grams,
        )

    def with_quantity(self, quantity: int) -> "LineItem":
        """Return a copy of the line with another quantity. Credit notes and partial invoices use it."""
        return dataclasses.replace(self, quantity=quantity)

    @property
    def is_free(self) -> bool:
        """True when the line costs nothing, for example a sample."""
        return self.total == 0

    def same_goods(self, other: "LineItem") -> bool:
        """Return True if both lines sell the same thing at the same price, whatever the quantity."""
        return self.with_quantity(1) == other.with_quantity(1)

    def describe(self) -> str:
        """Return the line in one phrase: "3 x Chair at 100.00"."""
        return f"{self.quantity} x {self.description} at {self.unit_price}"

    def with_unit_price(self, unit_price: Decimal) -> "LineItem":
        """Return a copy of the line with another unit price. Price adjustments use it."""
        return dataclasses.replace(self, unit_price=unit_price)

    @property
    def total_weight_grams(self) -> int:
        """Weight of all units of the line."""
        return self.weight_grams * self.quantity

    @property
    def total(self) -> Decimal:
        """Price of the line before document-level discounts and tax, rounded to cents."""
        return round_to_cents(self.unit_price * self.quantity)
