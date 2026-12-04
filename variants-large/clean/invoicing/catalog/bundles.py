"""Bundles: several products sold under one SKU."""

from collections.abc import Sequence
from dataclasses import dataclass
from decimal import Decimal

from invoicing.catalog.product import Product
from invoicing.core.money import ZERO, allocate_amount, percent_rate, round_to_cents, sum_amounts, to_non_negative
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

    def as_product(self) -> Product:
        """Return the bundle as a product that goes on invoice and order lines."""
        return Product(self.sku, self.name, self.unit_price, _shared_tax_category(self.components))


def _shared_tax_category(components: Sequence[tuple[Product, int]]) -> TaxCategory:
    """The tax category of the bundle: the one its components share, else standard."""
    categories = {product.tax_category for product, _ in components}
    return categories.pop() if len(categories) == 1 else TaxCategory.STANDARD
