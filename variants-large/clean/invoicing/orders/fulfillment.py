"""Fulfillment: shipments, partial shipments and backorders."""

from collections.abc import Mapping
from dataclasses import dataclass
from datetime import date

from invoicing.catalog.sku import normalize_sku
from invoicing.core.errors import OrderError


@dataclass(frozen=True)
class Shipment:
    """Goods that left the warehouse on one day."""

    sku: str
    quantity: int
    shipped_on: date

    def __post_init__(self) -> None:
        sku = normalize_sku(self.sku)
        if not sku:
            raise ValueError("sku must not be empty")
        if isinstance(self.quantity, bool) or not isinstance(self.quantity, int):
            raise TypeError("quantity must be a whole number")
        if self.quantity <= 0:
            raise ValueError("quantity must be positive")
        object.__setattr__(self, "sku", sku)


class Fulfillment:
    """What an order has shipped and what it has invoiced so far.

    ordered holds the quantity per SKU. Goods that are ordered and not yet
    shipped are on backorder. Goods that are shipped and not yet invoiced wait
    for the next invoice.
    """

    def __init__(self, ordered: Mapping[str, int]) -> None:
        self._ordered = dict(ordered)
        self._shipments: list[Shipment] = []
        self._invoiced: dict[str, int] = {}
        self._invoice_count = 0

    def ship(self, sku: str, quantity: int, on: date) -> Shipment:
        """Record a shipment and return it.

        Raise OrderError if the SKU was not ordered or the quantity is more
        than what is still on backorder.
        """
        shipment = Shipment(sku, quantity, on)
        if shipment.sku not in self._ordered:
            raise OrderError(f"order has no SKU {shipment.sku}")
        waiting = self.backorder.get(shipment.sku, 0)
        if shipment.quantity > waiting:
            raise OrderError(f"cannot ship {shipment.quantity} of {shipment.sku}, only {waiting} on backorder")
        self._shipments.append(shipment)
        return shipment

    @property
    def shipments(self) -> tuple[Shipment, ...]:
        return tuple(self._shipments)

    def shipped_quantity(self, sku: str) -> int:
        return sum(shipment.quantity for shipment in self._shipments if shipment.sku == sku)

    @property
    def backorder(self) -> dict[str, int]:
        """Units still to ship per SKU. SKUs that are fully shipped are left out."""
        waiting = {sku: quantity - self.shipped_quantity(sku) for sku, quantity in self._ordered.items()}
        return {sku: quantity for sku, quantity in waiting.items() if quantity}

    @property
    def is_complete(self) -> bool:
        """True when every ordered unit has shipped."""
        return not self.backorder

    @property
    def is_started(self) -> bool:
        """True when at least one unit has shipped."""
        return bool(self._shipments)

    def invoiced_quantity(self, sku: str) -> int:
        return self._invoiced.get(sku, 0)

    @property
    def uninvoiced(self) -> dict[str, int]:
        """Units shipped and not yet invoiced per SKU, in the order the SKUs were ordered."""
        waiting = {sku: self.shipped_quantity(sku) - self.invoiced_quantity(sku) for sku in self._ordered}
        return {sku: quantity for sku, quantity in waiting.items() if quantity}

    @property
    def invoice_count(self) -> int:
        """How many invoices the order has had."""
        return self._invoice_count

    def mark_invoiced(self) -> None:
        """Record that all shipped goods are on an invoice now."""
        for sku, quantity in self.uninvoiced.items():
            self._invoiced[sku] = self.invoiced_quantity(sku) + quantity
        self._invoice_count += 1
