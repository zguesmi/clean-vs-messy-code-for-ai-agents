from decimal import Decimal

from invoicing.line_item import LineItem
from invoicing.money import round_to_cents


class Invoice:
    def __init__(self) -> None:
        self._line_items: list[LineItem] = []

    def add(self, line_item: LineItem) -> None:
        self._line_items.append(line_item)

    @property
    def line_items(self) -> tuple[LineItem, ...]:
        return tuple(self._line_items)

    @property
    def total(self) -> Decimal:
        subtotal = sum((item.total for item in self._line_items), Decimal("0"))
        return round_to_cents(subtotal)
