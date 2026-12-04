"""Fulfillment: shipments, partial shipments, backorders and shipping charges."""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal

from invoicing.catalog.sku import normalize_sku
from invoicing.core.dates import days_between
from invoicing.core.errors import OrderError
from invoicing.core.money import ZERO, to_non_negative


@dataclass(frozen=True)
class Shipment:
    """Goods that left the warehouse on one day. tracking is the carrier's parcel number, if any."""

    sku: str
    quantity: int
    shipped_on: date
    tracking: str = field(default="", kw_only=True)

    def __post_init__(self) -> None:
        sku = normalize_sku(self.sku)
        if not sku:
            raise ValueError("sku must not be empty")
        if isinstance(self.quantity, bool) or not isinstance(self.quantity, int):
            raise TypeError("quantity must be a whole number")
        if self.quantity <= 0:
            raise ValueError("quantity must be positive")
        object.__setattr__(self, "sku", sku)
        object.__setattr__(self, "tracking", self.tracking.strip())


class Fulfillment:
    """What an order has shipped and what it has invoiced so far.

    ordered holds the quantity per SKU. Goods that are ordered and not yet
    shipped are on backorder. Goods that are shipped and not yet invoiced wait
    for the next invoice. The seller can close the backorder: the goods that
    have not shipped are then cancelled and the order counts as complete.
    """

    def __init__(self, ordered: Mapping[str, int]) -> None:
        self._ordered = dict(ordered)
        self._shipments: list[Shipment] = []
        self._invoiced: dict[str, int] = {}
        self._invoice_count = 0
        self._cancelled: dict[str, int] = {}

    def ship(self, sku: str, quantity: int, on: date, tracking: str = "") -> Shipment:
        """Record a shipment and return it.

        Raise OrderError if the SKU was not ordered or the quantity is more
        than what is still on backorder.
        """
        shipment = Shipment(sku, quantity, on, tracking=tracking)
        if shipment.sku not in self._ordered:
            raise OrderError(f"order has no SKU {shipment.sku}")
        waiting = self.backorder.get(shipment.sku, 0)
        if shipment.quantity > waiting:
            raise OrderError(f"cannot ship {shipment.quantity} of {shipment.sku}, only {waiting} on backorder")
        self._shipments.append(shipment)
        return shipment

    def ship_available(self, stock: Mapping[str, int], on: date) -> tuple[Shipment, ...]:
        """Ship what stock allows of every SKU on backorder and return the shipments.

        A SKU gets one shipment of the smaller of its backorder and its stock.
        SKUs without stock stay on backorder. Stock is not changed.
        """
        shipments = []
        for sku, waiting in self.backorder.items():
            quantity = min(waiting, max(stock.get(sku, 0), 0))
            if quantity:
                shipments.append(self.ship(sku, quantity, on))
        return tuple(shipments)

    def close_backorder(self) -> dict[str, int]:
        """Cancel the goods that have not shipped and return them per SKU.

        Raise OrderError if nothing has shipped yet. The order would then be empty.
        """
        if not self.is_started:
            raise OrderError("an order that has not shipped cannot close its backorder")
        closed = self.backorder
        for sku, quantity in closed.items():
            self._cancelled[sku] = self._cancelled.get(sku, 0) + quantity
        return closed

    @property
    def cancelled(self) -> dict[str, int]:
        """Units that were ordered and cancelled with the backorder, per SKU."""
        return dict(self._cancelled)

    @property
    def shipments(self) -> tuple[Shipment, ...]:
        return tuple(self._shipments)

    def shipped_quantity(self, sku: str) -> int:
        return sum(shipment.quantity for shipment in self._shipments if shipment.sku == sku)

    @property
    def backorder(self) -> dict[str, int]:
        """Units still to ship per SKU. SKUs that are fully shipped or cancelled are left out."""
        waiting = {
            sku: quantity - self.shipped_quantity(sku) - self._cancelled.get(sku, 0)
            for sku, quantity in self._ordered.items()
        }
        return {sku: quantity for sku, quantity in waiting.items() if quantity}

    @property
    def is_complete(self) -> bool:
        """True when every ordered unit has shipped or been cancelled."""
        return not self.backorder

    @property
    def is_started(self) -> bool:
        """True when at least one unit has shipped."""
        return bool(self._shipments)

    @property
    def last_shipped_on(self) -> date | None:
        """The day of the latest shipment, or None before the first one."""
        return max((shipment.shipped_on for shipment in self._shipments), default=None)

    def is_late(self, promised: date, today: date) -> bool:
        """Return True if goods are still on backorder after the promised day, or shipped after it."""
        if self.backorder and today > promised:
            return True
        return any(shipment.shipped_on > promised for shipment in self._shipments)

    def days_to_complete(self, ordered_on: date) -> int | None:
        """Return the days from the order day to the last shipment, or None while goods are on backorder."""
        if self.backorder or self.last_shipped_on is None:
            return None
        return days_between(ordered_on, self.last_shipped_on)

    def units_shipped_on(self, day: date) -> int:
        """Return how many units left the warehouse on a day, over all SKUs."""
        return sum(shipment.quantity for shipment in self._shipments if shipment.shipped_on == day)

    def shipping_days(self) -> tuple[date, ...]:
        """Return the days on which something shipped, earliest first, each day once."""
        return tuple(sorted({shipment.shipped_on for shipment in self._shipments}))

    def fraction_shipped(self) -> Decimal:
        """Return the share of the ordered units that has shipped, from 0 to 1, to four decimals.

        Cancelled units leave the base, so an order whose backorder was
        closed is fully shipped. An empty order counts as shipped.
        """
        ordered = sum(self._ordered.values()) - sum(self._cancelled.values())
        if ordered <= 0:
            return Decimal("1.0000")
        shipped = sum(shipment.quantity for shipment in self._shipments)
        return (Decimal(shipped) / ordered).quantize(Decimal("0.0001"))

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


@dataclass(frozen=True)
class ShippingRates:
    """What shipping costs.

    bands pairs the heaviest parcel of a band, in grams, with its charge.
    Bands are checked from the lightest one. A parcel of unknown weight
    (zero grams) pays the lightest band. A parcel heavier than the last band
    cannot ship in one piece.

    Orders of at least free_from, as net amount of the goods, ship free.
    Parcels to a country other than home_country pay the international
    surcharge on top of the band charge.
    """

    bands: Sequence[tuple[int, Decimal]]
    free_from: Decimal | None = None
    international_surcharge: Decimal = ZERO
    home_country: str = ""

    def __post_init__(self) -> None:
        bands = tuple(sorted((limit, to_non_negative(charge, "charge")) for limit, charge in self.bands))
        if not bands:
            raise ValueError("shipping rates need at least one band")
        if any(limit <= 0 for limit, _ in bands):
            raise ValueError("band weights must be positive")
        if len({limit for limit, _ in bands}) != len(bands):
            raise ValueError("two bands have the same weight")
        object.__setattr__(self, "bands", bands)
        if self.free_from is not None:
            object.__setattr__(self, "free_from", to_non_negative(self.free_from, "free_from"))
        object.__setattr__(self, "international_surcharge", to_non_negative(self.international_surcharge, "international_surcharge"))
        object.__setattr__(self, "home_country", self.home_country.strip().upper())

    def describe(self) -> tuple[str, ...]:
        """Describe the rates in lines: one per band, then the free shipping limit and the surcharge when there are any."""
        lines = []
        previous = 0
        for limit, charge in self.bands:
            lines.append(f"{previous + 1} to {limit} g: {charge}")
            previous = limit
        if self.free_from is not None:
            lines.append(f"Free from {self.free_from}")
        if self.home_country and self.international_surcharge:
            lines.append(f"Outside {self.home_country}: plus {self.international_surcharge}")
        return tuple(lines)

    def band_for(self, weight_grams: int) -> tuple[int, Decimal] | None:
        """Return the band a parcel of a weight pays in, as the heaviest weight of the band and its charge.

        None when the parcel is heavier than the last band. An unknown weight
        (zero grams) is in the lightest band.
        """
        return next(((limit, charge) for limit, charge in self.bands if weight_grams <= limit), None)

    @property
    def heaviest_parcel_grams(self) -> int:
        return self.bands[-1][0]

    def charge(self, weight_grams: int, goods_net: Decimal, destination_country: str) -> Decimal:
        """Return the shipping charge of one parcel.

        Args:
            weight_grams: Weight of the parcel. Zero means unknown.
            goods_net: Net amount of the goods in the parcel, after discounts.
            destination_country: Country code the parcel goes to.

        Raises:
            OrderError: If the parcel is heavier than the last band.
        """
        if weight_grams > self.heaviest_parcel_grams:
            raise OrderError(f"a parcel of {weight_grams} g is above the limit of {self.heaviest_parcel_grams} g")
        if self.free_from is not None and goods_net >= self.free_from:
            return ZERO
        charge = next(charge for limit, charge in self.bands if weight_grams <= limit)
        if self.home_country and destination_country.strip().upper() != self.home_country:
            charge += self.international_surcharge
        return charge


@dataclass(frozen=True)
class Parcel:
    """Goods that ship in one box: units per SKU and the weight of all of them."""

    items: tuple[tuple[str, int], ...]
    weight_grams: int

    @property
    def units(self) -> int:
        return sum(quantity for _, quantity in self.items)


def split_into_parcels(units: Mapping[str, int], weights: Mapping[str, int], max_grams: int) -> tuple[Parcel, ...]:
    """Pack units into as few parcels as a simple rule finds, none heavier than max_grams.

    The heaviest units are packed first, each into the first parcel that
    still has room. Units of unknown weight (zero grams) fit anywhere. SKUs
    without a weight in weights have an unknown weight.

    Args:
        units: Units to pack per SKU.
        weights: Weight of one unit per SKU, in grams.
        max_grams: The most one parcel may weigh.

    Raises:
        OrderError: If one unit is heavier than a parcel may be.
    """
    packed: list[dict[str, int]] = []
    loads: list[int] = []
    for sku in sorted(units, key=lambda name: (-weights.get(name, 0), name)):
        weight = weights.get(sku, 0)
        if weight > max_grams:
            raise OrderError(f"one unit of {sku} weighs {weight} g, above the parcel limit of {max_grams} g")
        for _ in range(units[sku]):
            index = next((i for i, load in enumerate(loads) if load + weight <= max_grams), None)
            if index is None:
                packed.append({})
                loads.append(0)
                index = len(loads) - 1
            packed[index][sku] = packed[index].get(sku, 0) + 1
            loads[index] += weight
    return tuple(Parcel(tuple(sorted(items.items())), load) for items, load in zip(packed, loads))


def shipping_quote(
    units: Mapping[str, int], weights: Mapping[str, int], goods_net: Decimal, destination_country: str, rates: "ShippingRates"
) -> tuple[Decimal, tuple[Parcel, ...]]:
    """Return what shipping goods costs and how they are packed.

    The goods are packed into parcels no heavier than the heaviest band. Each
    parcel pays its own band charge. The free shipping limit looks at the net
    of all the goods together: when it is reached, no parcel pays.

    Raises:
        OrderError: If one unit is heavier than the heaviest band.
    """
    parcels = split_into_parcels(units, weights, rates.heaviest_parcel_grams)
    if not parcels:
        return ZERO, ()
    charge = sum((rates.charge(parcel.weight_grams, goods_net, destination_country) for parcel in parcels), ZERO)
    return charge, parcels


DEFAULT_SHIPPING_RATES = ShippingRates(
    bands=(
        (500, Decimal("4.90")),
        (2000, Decimal("7.90")),
        (10000, Decimal("14.90")),
        (30000, Decimal("29.90")),
    ),
    free_from=Decimal("100.00"),
    international_surcharge=Decimal("10.00"),
    home_country="DE",
)
