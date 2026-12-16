"""Bundles: several products sold under one SKU."""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from decimal import Decimal

from invoicing.catalog.product import Product
from invoicing.catalog.sku import normalize_sku
from invoicing.core.money import ZERO, allocate_amount, percent_of, percent_rate, round_to_cents, sum_amounts, to_non_negative
from invoicing.tax.category import TaxCategory


@dataclass(frozen=True)
class Bundle:
    """A set of products that customers buy as one item at one price.

    components is a sequence of (product, quantity) pairs. The bundle has its
    own SKU and its own unit price. It is usually cheaper than buying the
    components one by one.
    """

    sku: str
    name: str
    components: Sequence[tuple[Product, int]]
    unit_price: Decimal

    def __post_init__(self) -> None:
        components = tuple((product, quantity) for product, quantity in self.components)
        if not components:
            raise ValueError("a bundle needs at least one component")
        for product, quantity in components:
            if isinstance(quantity, bool) or not isinstance(quantity, int):
                raise TypeError(f"quantity of {product.sku} must be a whole number")
            if quantity <= 0:
                raise ValueError(f"quantity of {product.sku} must be positive")
        skus = [product.sku for product, _ in components]
        if len(set(skus)) != len(skus):
            raise ValueError("a bundle lists each component once")
        # Build the product first: it validates and normalizes sku, name and price.
        product = Product(self.sku, self.name, self.unit_price, _shared_tax_category(components))
        object.__setattr__(self, "sku", product.sku)
        object.__setattr__(self, "name", product.name)
        object.__setattr__(self, "unit_price", product.unit_price)
        object.__setattr__(self, "components", components)

    @property
    def component_skus(self) -> tuple[str, ...]:
        """The SKUs of the components, in the order given."""
        return tuple(product.sku for product, _ in self.components)

    @property
    def components_price(self) -> Decimal:
        """What the components cost when bought one by one at list price."""
        return sum_amounts(round_to_cents(product.unit_price * quantity) for product, quantity in self.components)

    @property
    def savings(self) -> Decimal:
        """How much a customer saves against buying the components one by one.

        The result is zero when the bundle costs as much as its components or more.
        """
        return max(self.components_price - self.unit_price, ZERO)

    @property
    def discount_percent(self) -> Decimal:
        """The savings as a percentage of the component price, rounded to two decimals.

        A bundle that saves nothing has a discount of zero.
        """
        if self.components_price == 0:
            return ZERO
        return percent_rate(self.savings, self.components_price)

    def expand(self, quantity: int = 1) -> dict[str, int]:
        """Return the units of each component SKU in a number of bundles.

        Warehouses pick components, not bundles.
        """
        return {product.sku: component_quantity * quantity for product, component_quantity in self.components}

    def component_allocation(self) -> dict[str, Decimal]:
        """Return how the bundle price is shared over its components, per bundle.

        The bundle price is split in proportion to the list price of each
        component line, in whole cents. Credit notes use it to credit a single
        component. The shares add up to the bundle price.
        """
        weights = [round_to_cents(product.unit_price * quantity) for product, quantity in self.components]
        if not any(weights):
            weights = [quantity for _, quantity in self.components]
        shares = allocate_amount(self.unit_price, weights)
        return dict(zip(self.component_skus, shares))

    def units_available(self, available: Mapping[str, int]) -> int:
        """Return how many whole bundles can be made from the units available.

        Args:
            available: Units available per component SKU. A missing SKU has none.
        """
        return min(available.get(product.sku, 0) // quantity for product, quantity in self.components)

    def limiting_component(self, available: Mapping[str, int]) -> str:
        """Return the SKU of the component that runs out first, the one that limits units_available.

        On a tie the component that is listed first wins.
        """
        return min(self.components, key=lambda pair: available.get(pair[0].sku, 0) // pair[1])[0].sku

    @property
    def cost_price(self) -> Decimal | None:
        """What the components cost together, or None when the cost of a component is not known."""
        costs = [product.cost_price for product, _ in self.components]
        if any(cost is None for cost in costs):
            return None
        return sum_amounts(round_to_cents(cost * quantity) for cost, (_, quantity) in zip(costs, self.components))

    @classmethod
    def with_discount(cls, sku: str, name: str, components: Sequence[tuple[Product, int]], discount_percent: Decimal) -> "Bundle":
        """Make a bundle that is a percentage cheaper than its components bought one by one.

        Raises:
            ValueError: If the discount is not from 0 up to 100.
        """
        if not ZERO <= discount_percent <= 100:
            raise ValueError("discount_percent must be between 0 and 100")
        list_price = sum_amounts(round_to_cents(product.unit_price * quantity) for product, quantity in components)
        return cls(sku, name, components, list_price - percent_of(list_price, discount_percent))

    def contains(self, sku: str) -> bool:
        """Return True if the SKU is a component of the bundle."""
        return normalize_sku(sku) in self.component_skus

    def quantity_of(self, sku: str) -> int:
        """Return how many units of a component one bundle holds. Zero for a SKU that is not a component."""
        key = normalize_sku(sku)
        return next((quantity for product, quantity in self.components if product.sku == key), 0)

    def substitute(self, sku: str, replacement: Product) -> "Bundle":
        """Return a copy of the bundle where one component is swapped for another product, in the same place and quantity.

        The price does not change.

        Raises:
            ValueError: If the SKU is not a component, or the replacement is a component already.
        """
        key = normalize_sku(sku)
        if not self.contains(key):
            raise ValueError(f"{key} is not a component of bundle {self.sku}")
        if replacement.sku != key and self.contains(replacement.sku):
            raise ValueError(f"{replacement.sku} is a component of bundle {self.sku} already")
        swapped = [(replacement, quantity) if product.sku == key else (product, quantity) for product, quantity in self.components]
        return Bundle(self.sku, self.name, swapped, self.unit_price)

    def scaled(self, factor: int, sku: str, name: str) -> "Bundle":
        """Return a bundle that holds factor times the units of every component, at factor times the price.

        Use it for a double pack of a bundle. The new bundle needs its own SKU and name.

        Raises:
            ValueError: If factor is below two.
        """
        if factor < 2:
            raise ValueError("factor must be at least 2")
        return Bundle(sku, name, [(product, quantity * factor) for product, quantity in self.components], self.unit_price * factor)

    def pricing_warnings(self) -> tuple[str, ...]:
        """Return what looks wrong with the price of the bundle, or an empty tuple.

        A bundle that costs more than its components bought one by one has no
        point. A bundle that costs less than its components cost the business
        loses money on every sale.
        """
        warnings = []
        if self.unit_price > self.components_price:
            warnings.append(f"bundle {self.sku} costs more than its components together")
        cost = self.cost_price
        if cost is not None and self.unit_price < cost:
            warnings.append(f"bundle {self.sku} is priced below the cost of its components")
        return tuple(warnings)

    def as_product(self) -> Product:
        """Return the bundle as a product that goes on invoice and order lines."""
        return Product(self.sku, self.name, self.unit_price, _shared_tax_category(self.components), cost_price=self.cost_price)


def _shared_tax_category(components: Sequence[tuple[Product, int]]) -> TaxCategory:
    """The tax category of the bundle: the one its components share, else standard."""
    categories = {product.tax_category for product, _ in components}
    return categories.pop() if len(categories) == 1 else TaxCategory.STANDARD
