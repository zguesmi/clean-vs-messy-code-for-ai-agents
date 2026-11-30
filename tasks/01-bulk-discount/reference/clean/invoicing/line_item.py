from dataclasses import dataclass
from decimal import Decimal

BULK_QUANTITY = 10
BULK_DISCOUNT_RATE = Decimal("0.10")


@dataclass(frozen=True)
class LineItem:
    description: str
    unit_price: Decimal
    quantity: int

    def __post_init__(self) -> None:
        if self.quantity <= 0:
            raise ValueError("quantity must be positive")
        if self.unit_price < 0:
            raise ValueError("unit_price must not be negative")

    @property
    def total(self) -> Decimal:
        gross = self.unit_price * self.quantity
        if self.quantity >= BULK_QUANTITY:
            return gross * (1 - BULK_DISCOUNT_RATE)
        return gross
