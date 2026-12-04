"""Customer price lists: contract prices that replace catalog list prices."""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import date
from decimal import Decimal

from invoicing.catalog.product import Product
from invoicing.catalog.sku import normalize_sku
from invoicing.core.money import ZERO, parse_amount, percent_of, round_to_cents, to_non_negative


@dataclass(frozen=True)
class PriceQuote:
    """What a customer pays for a quantity of a product, and why."""

    sku: str
    quantity: int
    list_price: Decimal
    unit_price: Decimal
    reason: str

    @property
    def total(self) -> Decimal:
        """The price of all units, rounded to cents."""
        return round_to_cents(self.unit_price * self.quantity)

    @property
    def saving(self) -> Decimal:
        """What all units cost less than at list price."""
        return round_to_cents(self.list_price * self.quantity) - self.total


class PriceList:
    """Contract prices by SKU, agreed with one customer.

    A contract price only ever lowers the price: when it is above the list
    price, the list price applies.

    A price list can be valid for a time only: valid_from and valid_until are
    the first and the last day, and either may be left out. Outside that time
    the list prices apply.

    A SKU can also have quantity breaks: from a number of units on, a lower
    contract price applies. breaks maps a SKU to pairs of the smallest
    quantity and the price from there on. The base contract price applies
    below the first break.
    """

    def __init__(
        self,
        prices_by_sku: Mapping[str, Decimal] | None = None,
        *,
        valid_from: date | None = None,
        valid_until: date | None = None,
        breaks: Mapping[str, Sequence[tuple[int, Decimal]]] | None = None,
    ) -> None:
        if valid_from is not None and valid_until is not None and valid_until < valid_from:
            raise ValueError("price list ends before it starts")
        self._valid_from = valid_from
        self._valid_until = valid_until
        self._prices: dict[str, Decimal] = {}
        for sku, price in (prices_by_sku or {}).items():
            price = to_non_negative(price, f"price of {sku}")
            normalized_sku = normalize_sku(sku)
            if normalized_sku in self._prices:
                raise ValueError(f"price list has two prices for SKU {normalized_sku}")
            self._prices[normalized_sku] = price
        self._breaks = {normalize_sku(sku): _clean_breaks(sku, pairs) for sku, pairs in (breaks or {}).items()}

    @classmethod
    def percent_off(cls, products: Sequence[Product], percent: Decimal, **validity: date | None) -> "PriceList":
        """Make a price list that gives a percentage off the list price of the given products.

        Args:
            products: The products the contract covers.
            percent: The percentage off, from 0 up to 100.
            **validity: valid_from and valid_until, as in the constructor.

        Raises:
            ValueError: If percent is outside 0 to 100.
        """
        if not ZERO <= percent <= 100:
            raise ValueError("percent must be between 0 and 100")
        prices = {product.sku: product.unit_price - percent_of(product.unit_price, percent) for product in products}
        return cls(prices, **validity)

    def is_valid_on(self, day: date) -> bool:
        """Return True if the price list is in force on a day."""
        return (self._valid_from is None or day >= self._valid_from) and (
            self._valid_until is None or day <= self._valid_until
        )

    def price_for(self, product: Product, quantity: int = 1, on: date | None = None) -> Decimal:
        """Return the unit price this customer pays for the product.

        Args:
            product: The product to price.
            quantity: The units bought. Quantity breaks use it.
            on: The day of the purchase. None skips the validity check.
        """
        if on is not None and not self.is_valid_on(on):
            return product.unit_price
        contract_price = self._contract_price(product.sku, quantity)
        if contract_price is None:
            return product.unit_price
        return min(contract_price, product.unit_price)

    def quote(self, product: Product, quantity: int = 1, on: date | None = None) -> "PriceQuote":
        """Return the price of a product for a quantity on a day, with where it comes from.

        The reason is "list price" when this list has no price for the SKU,
        "list price (outside validity)" when the list is not valid on the day,
        "list price (contract price is higher)" when the contract price is
        not lower, "quantity break" when a break set the price, and
        "contract price" otherwise.
        """
        list_price = product.unit_price
        if on is not None and not self.is_valid_on(on):
            return PriceQuote(product.sku, quantity, list_price, list_price, "list price (outside validity)")
        contract = self._contract_price(product.sku, quantity)
        if contract is None:
            return PriceQuote(product.sku, quantity, list_price, list_price, "list price")
        if contract >= list_price:
            return PriceQuote(product.sku, quantity, list_price, list_price, "list price (contract price is higher)")
        broken = any(quantity >= minimum for minimum, _ in self._breaks.get(product.sku, ()))
        return PriceQuote(product.sku, quantity, list_price, contract, "quantity break" if broken else "contract price")

    def saving_for(self, product: Product, quantity: int = 1, on: date | None = None) -> Decimal:
        """Return how much less than the list price one unit costs on this price list."""
        return product.unit_price - self.price_for(product, quantity, on)

    def _contract_price(self, sku: str, quantity: int) -> Decimal | None:
        price = self._prices.get(sku)
        for minimum, break_price in self._breaks.get(sku, ()):
            if quantity >= minimum:
                price = break_price
        return price

    def to_rows(self) -> list[dict[str, str]]:
        """Return the price list as rows of text: the contract prices first, then the quantity breaks, each sorted by SKU.

        A row has sku, price and, for a break, min_quantity. from_rows reads the rows back.
        """
        rows = [{"sku": sku, "price": str(price)} for sku, price in sorted(self._prices.items())]
        for sku, pairs in sorted(self._breaks.items()):
            rows += [{"sku": sku, "min_quantity": str(minimum), "price": str(price)} for minimum, price in pairs]
        return rows

    @classmethod
    def from_rows(cls, rows: Sequence[Mapping[str, str]]) -> "PriceList":
        """Build a price list from the rows of to_rows.

        Raises:
            ValueError: If a row has no sku or price, or a number is not valid.
        """
        prices: dict[str, Decimal] = {}
        breaks: dict[str, list[tuple[int, Decimal]]] = {}
        for row in rows:
            if not row.get("sku", "").strip() or not row.get("price", "").strip():
                raise ValueError("a price list row needs a sku and a price")
            price = parse_amount(row["price"])
            if row.get("min_quantity", "").strip():
                breaks.setdefault(row["sku"], []).append((int(row["min_quantity"]), price))
            else:
                prices[row["sku"]] = price
        return cls(prices, breaks=breaks)

    def below_cost(self, products: Sequence[Product], quantity: int = 1) -> tuple[Product, ...]:
        """Return the products that this price list sells for less than they cost, in the order given.

        Products without a cost price are left out. The price counts the quantity breaks for the quantity.
        """
        return tuple(
            product
            for product in products
            if product.cost_price is not None and self.price_for(product, quantity) < product.cost_price
        )

    def skus(self) -> tuple[str, ...]:
        """Return the SKUs the price list has a price or a quantity break for, sorted."""
        return tuple(sorted(self._skus()))

    def merged_with(self, other: "PriceList") -> "PriceList":
        """Return a price list that holds the prices of both. Where both have a price, the lower one wins.

        Quantity breaks of both lists are kept. The result is valid on the days both lists are valid.
        """
        prices = dict(self._prices)
        for sku, price in other._prices.items():
            prices[sku] = min(price, prices.get(sku, price))
        breaks = {sku: list(pairs) for sku, pairs in self._breaks.items()}
        for sku, pairs in other._breaks.items():
            combined = {minimum: price for minimum, price in breaks.get(sku, [])}
            for minimum, price in pairs:
                combined[minimum] = min(price, combined.get(minimum, price))
            breaks[sku] = list(combined.items())
        starts = [day for day in (self._valid_from, other._valid_from) if day is not None]
        ends = [day for day in (self._valid_until, other._valid_until) if day is not None]
        return PriceList(prices, valid_from=max(starts, default=None), valid_until=min(ends, default=None), breaks=breaks)

    def savings_table(self, products: Sequence[Product], quantity: int = 1) -> dict[str, Decimal]:
        """Return how much each product costs less than the list price, by SKU. Products without a saving are left out."""
        table = {product.sku: self.saving_for(product, quantity) for product in products}
        return {sku: saving for sku, saving in table.items() if saving > 0}

    def __contains__(self, sku: object) -> bool:
        return isinstance(sku, str) and normalize_sku(sku) in self._skus()

    def __len__(self) -> int:
        return len(self._skus())

    def _skus(self) -> set[str]:
        return set(self._prices) | set(self._breaks)


def _clean_breaks(sku: str, pairs: Sequence[tuple[int, Decimal]]) -> tuple[tuple[int, Decimal], ...]:
    cleaned = []
    for minimum, price in sorted(pairs, key=lambda pair: pair[0]):
        if isinstance(minimum, bool) or not isinstance(minimum, int) or minimum < 2:
            raise ValueError(f"a quantity break of {sku} must start at 2 units or more")
        if cleaned and cleaned[-1][0] == minimum:
            raise ValueError(f"{sku} has two breaks at {minimum} units")
        cleaned.append((minimum, to_non_negative(price, f"break price of {sku}")))
    return tuple(cleaned)
