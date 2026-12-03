"""Customer price lists: contract prices that replace catalog list prices."""

from collections.abc import Mapping
from decimal import Decimal

from invoicing.catalog.product import Product
from invoicing.catalog.sku import normalize_sku
from invoicing.core.money import to_non_negative


class PriceList:
    """Contract prices by SKU, agreed with one customer.

    A contract price only ever lowers the price: when it is above the list
    price, the list price applies.
    """

    def __init__(self, prices_by_sku: Mapping[str, Decimal] | None = None) -> None:
        self._prices: dict[str, Decimal] = {}
        for sku, price in (prices_by_sku or {}).items():
            price = to_non_negative(price, f"price of {sku}")
            normalized_sku = normalize_sku(sku)
            if normalized_sku in self._prices:
                raise ValueError(f"price list has two prices for SKU {normalized_sku}")
            self._prices[normalized_sku] = price

    def price_for(self, product: Product) -> Decimal:
        """Return the unit price this customer pays for the product."""
        contract_price = self._prices.get(product.sku)
        if contract_price is None:
            return product.unit_price
        return min(contract_price, product.unit_price)

    def __contains__(self, sku: object) -> bool:
        return isinstance(sku, str) and normalize_sku(sku) in self._prices

    def __len__(self) -> int:
        return len(self._prices)
