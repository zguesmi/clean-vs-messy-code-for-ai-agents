"""Line items: one product or service, its price, and how many were sold."""

import dataclasses
from dataclasses import dataclass
from decimal import Decimal

from invoicing.catalog.product import Product
from invoicing.core.money import round_to_cents, to_non_negative
from invoicing.tax.category import TaxCategory, parse_category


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

    def to_dict(self) -> dict[str, object]:
        """Return the line as a dict of plain values: text, whole numbers and amounts as text. from_dict reads it back."""
        return {
            "description": self.description,
            "unit_price": str(self.unit_price),
            "quantity": self.quantity,
            "tax_category": self.tax_category.value,
            "sku": self.sku,
            "weight_grams": self.weight_grams,
        }

    @classmethod
    def from_dict(cls, data: dict[str, object]) -> "LineItem":
        """Make a line from the dict that to_dict gives. Fields may be left out where the constructor has defaults.

        Raises:
            ValueError: If a required field is missing or a value is not valid.
        """
        for field in ("description", "unit_price", "quantity"):
            if field not in data:
                raise ValueError(f"line is missing {field}")
        return cls(
            str(data["description"]),
            Decimal(str(data["unit_price"])),
            _whole_number(data["quantity"], "quantity"),
            parse_category(str(data.get("tax_category", "standard"))),
            str(data.get("sku", "")),
            _whole_number(data.get("weight_grams", 0), "weight_grams"),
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

    def split(self, quantity: int) -> tuple["LineItem", "LineItem"]:
        """Split the line into one of the given quantity and one with the rest. Use it to ship or credit part of a line.

        Raises:
            ValueError: If quantity is not between 1 and one less than the quantity of the line.
        """
        if not 0 < quantity < self.quantity:
            raise ValueError(f"cannot split {self.quantity} units at {quantity}")
        return self.with_quantity(quantity), self.with_quantity(self.quantity - quantity)

    def merged_with(self, other: "LineItem") -> "LineItem":
        """Return one line with the units of both lines. Raise ValueError unless they sell the same goods at the same price."""
        if not self.same_goods(other):
            raise ValueError("lines can only be merged when they sell the same goods at the same price")
        return self.with_quantity(self.quantity + other.quantity)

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


def _whole_number(value: object, field: str) -> int:
    if isinstance(value, bool) or not isinstance(value, (int, str)) or (isinstance(value, str) and not value.strip().lstrip("-").isdigit()):
        raise ValueError(f"{field} must be a whole number, got {value!r}")
    return int(value)
