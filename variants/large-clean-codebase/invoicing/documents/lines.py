"""The list of lines that invoices, orders and credit notes share."""

from collections.abc import Iterable, Sequence
from datetime import date
from decimal import Decimal

from invoicing.catalog.product import Product
from invoicing.catalog.price_list import PriceList
from invoicing.core.errors import InvoicingError
from invoicing.core.money import sum_amounts
from invoicing.documents.line_item import LineItem
from invoicing.tax.category import TaxCategory


class LineList:
    """The ordered lines of one document.

    owner is the kind of document, such as "invoice". It appears in error
    messages.
    """

    def __init__(self, owner: str, line_items: Iterable[LineItem] = ()) -> None:
        self._owner = owner
        self._items: list[LineItem] = list(line_items)

    def add(self, line_item: LineItem) -> None:
        self._items.append(line_item)

    def add_product(
        self, product: Product, quantity: int, price_list: PriceList | None = None, on: date | None = None
    ) -> LineItem:
        """Add a line for a catalog product and return it.

        The line uses the price from price_list if given, else the list price.
        The price list may give a lower price for the quantity and for the day on.
        """
        unit_price = price_list.price_for(product, quantity, on) if price_list is not None else product.unit_price
        line_item = LineItem.from_product(product, quantity, unit_price)
        self.add(line_item)
        return line_item

    def remove(self, line_item: LineItem) -> None:
        """Remove the first line equal to line_item. Raise InvoicingError if there is none."""
        try:
            self._items.remove(line_item)
        except ValueError:
            raise InvoicingError(f"{self._owner} has no line {line_item.description!r}") from None

    def merge_duplicates(self) -> None:
        """Join lines that are equal except for their quantity.

        The merged line takes the place of the first of its lines. Quantities are added.
        """
        merged: dict[LineItem, int] = {}
        for item in self._items:
            key = item.with_quantity(1)
            merged[key] = merged.get(key, 0) + item.quantity
        self._items = [key.with_quantity(quantity) for key, quantity in merged.items()]

    def remove_sku(self, sku: str) -> int:
        """Remove every line of a SKU and return how many lines went. The SKU must be normalized."""
        kept = [item for item in self._items if item.sku != sku]
        removed = len(self._items) - len(kept)
        self._items = kept
        return removed

    def skus(self) -> tuple[str, ...]:
        """Return the SKUs of the lines, each once, in the order they first appear. Lines without a SKU are left out."""
        return tuple(dict.fromkeys(item.sku for item in self._items if item.sku))

    def find(self, sku: str) -> tuple[LineItem, ...]:
        """Return the lines of a SKU in order. The SKU must be normalized."""
        return tuple(item for item in self._items if item.sku == sku)

    def replace(self, old: LineItem, new: LineItem) -> None:
        """Swap the first line equal to old for new, in the same place. Raise InvoicingError if there is none."""
        try:
            position = self._items.index(old)
        except ValueError:
            raise InvoicingError(f"{self._owner} has no line {old.description!r}") from None
        self._items[position] = new

    def largest(self) -> LineItem | None:
        """Return the line with the highest total, the first one on a tie, or None without lines."""
        return max(self._items, key=lambda item: item.total, default=None)

    @property
    def total_weight_grams(self) -> int:
        return sum(item.total_weight_grams for item in self._items)

    @property
    def items(self) -> tuple[LineItem, ...]:
        return tuple(self._items)

    def __len__(self) -> int:
        return len(self._items)

    def quantity_of(self, sku: str) -> int:
        """Return how many units of a SKU the lines hold. The SKU must be normalized."""
        return sum(item.quantity for item in self._items if item.sku == sku)


def subtotals_by_category(line_items: Sequence[LineItem]) -> dict[TaxCategory, Decimal]:
    """Subtotal of each category that has lines, in TaxCategory order."""
    subtotals = {}
    for category in TaxCategory:
        lines = [item for item in line_items if item.tax_category is category]
        if lines:
            subtotals[category] = sum_amounts(item.total for item in lines)
    return subtotals


def lines_subtotal(line_items: Iterable[LineItem]) -> Decimal:
    """Return the sum of the line totals. An empty list gives 0.00."""
    return sum_amounts(item.total for item in line_items)


def quantities_by_sku(line_items: Iterable[LineItem]) -> dict[str, int]:
    """Return the units of each SKU over all lines, in the order the SKUs first appear.

    Lines without a SKU are counted under the empty text.
    """
    quantities: dict[str, int] = {}
    for item in line_items:
        quantities[item.sku] = quantities.get(item.sku, 0) + item.quantity
    return quantities
