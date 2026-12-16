"""Products the business sells."""

import dataclasses
from dataclasses import dataclass
from decimal import Decimal

from invoicing.catalog.sku import is_valid_ean13, normalize_sku
from invoicing.core.money import HUNDRED, percent_rate, round_to_cents, to_non_negative
from invoicing.tax.category import TaxCategory


@dataclass(frozen=True)
class Product:
    """Something the business sells, with its list price.

    The SKU is stored in upper case, so lookups ignore case.

    weight_grams is the weight of one unit, used for shipping. Zero means the
    weight is not known. A product that is not active is no longer sold.
    Orders take at least min_order_quantity units, and a multiple of
    order_multiple units, such as boxes of six. cost_price is what one unit
    costs the business. It is None when the cost is not known.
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
    cost_price: Decimal | None = None
    barcode: str = ""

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
        if self.cost_price is not None:
            object.__setattr__(self, "cost_price", to_non_negative(self.cost_price, "cost_price"))
        barcode = "".join(self.barcode.split())
        if barcode and not is_valid_ean13(barcode):
            raise ValueError(f"not a valid EAN-13 barcode: {self.barcode!r}")
        object.__setattr__(self, "barcode", barcode)

    def label(self) -> str:
        """Return the product as one line for lists: "NB-01 Notebook 2.50". A product that is not sold shows "(discontinued)"."""
        text = f"{self.sku} {self.name} {self.unit_price}"
        return text if self.active else f"{text} (discontinued)"

    def with_weight(self, weight_grams: int) -> "Product":
        """Return a copy of the product with another unit weight."""
        return dataclasses.replace(self, weight_grams=weight_grams)

    def with_order_rules(self, min_order_quantity: int = 1, order_multiple: int = 1) -> "Product":
        """Return a copy with other quantity rules for orders."""
        return dataclasses.replace(self, min_order_quantity=min_order_quantity, order_multiple=order_multiple)

    def allowed_quantities(self, limit: int) -> tuple[int, ...]:
        """Return the quantities up to limit that an order may hold: from the minimum, in steps of the order multiple."""
        return tuple(quantity for quantity in range(self.min_order_quantity, limit + 1) if quantity % self.order_multiple == 0)

    def with_price(self, unit_price: Decimal) -> "Product":
        """Return a copy of the product with another list price."""
        return dataclasses.replace(self, unit_price=unit_price)

    @property
    def margin(self) -> Decimal | None:
        """The profit on one unit at list price: the price less the cost. None when the cost is not known."""
        if self.cost_price is None:
            return None
        return self.unit_price - self.cost_price

    @property
    def margin_percent(self) -> Decimal | None:
        """The margin as a percentage of the list price, to two decimals.

        None when the cost is not known or the price is zero.
        """
        if self.margin is None or self.unit_price == 0:
            return None
        return percent_rate(self.margin, self.unit_price) if self.margin >= 0 else -percent_rate(-self.margin, self.unit_price)

    def price_for_margin(self, margin_percent: Decimal) -> Decimal:
        """Return the list price that gives a margin in percent over the cost, rounded to cents.

        Raises:
            ValueError: If the cost is not known or the margin is not below 100 percent.
        """
        if self.cost_price is None:
            raise ValueError(f"product {self.sku} has no cost price")
        if margin_percent >= 100:
            raise ValueError("the margin must be below 100 percent")
        return round_to_cents(self.cost_price / (1 - margin_percent / HUNDRED))

    @property
    def weight_kilograms(self) -> Decimal:
        """The weight of one unit in kilograms, to three decimals."""
        return (Decimal(self.weight_grams) / 1000).quantize(Decimal("0.001"))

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
