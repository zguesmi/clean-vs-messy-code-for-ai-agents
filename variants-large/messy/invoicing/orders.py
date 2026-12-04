from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import date, timedelta
from decimal import Decimal, ROUND_HALF_UP
from enum import Enum

from invoicing.utils import (
    add_business_days,
    format_number,
    HolidayCalendar,
    HUNDRED,
    rnd,
    sum_amounts,
    to_non_negative,
    ZERO,
)
from invoicing.models import (
    attach_coupon,
    bill_to,
    Catalog,
    check_new_order,
    Coupon,
    credit_check,
    CreditCheck,
    Customer,
    CustomerTier,
    DEFAULT_TAX_TABLE,
    InvoiceTotals,
    item_row,
    join_sections,
    LineItem,
    LineList,
    normalize_sku,
    OrderError,
    plural,
    PriceList,
    Product,
    quantities_by_sku,
    SHIPPING_SKU,
    Stock,
    summary_rows,
    tax_rates_for,
    TaxCategory,
    TaxLine,
    TaxTable,
    text_table,
    wrap,
)
from invoicing.invoice import _calc_inv, Invoice


def render_order(order: Order) -> str:
    """Return the order as text: header, one row per line, totals, then what has shipped and what waits.

    Shipments and backorder show once the order is confirmed.
    """
    return join_sections(
        [
            _order_header(order),
            [item_row(item) for item in order.line_items],
            summary_rows(order.totals, order.customer, order.coupon, order.tax_table),
            _shipments(order),
            _backorder(order),
            wrap(order.notes),
        ]
    )


def _order_header(order: Order) -> list[str]:
    title = f"Order {order.number}" if order.number else "Order"
    lines = [title, f"Date: {order.order_date.isoformat()}", f"Status: {order.status.value}"]
    if order.purchase_order:
        lines.append(f"Your order: {order.purchase_order}")
    lines.append(bill_to(order.customer))
    return lines


def _shipments(order: Order) -> list[str]:
    if not order.shipments:
        return []
    rows = [
        [shipment.shipped_on.isoformat(), shipment.sku, str(shipment.quantity), shipment.tracking]
        for shipment in order.shipments
    ]
    return ["Shipments", *text_table(["Shipped", "SKU", "Units", "Tracking"], rows, right_aligned={2})]


def _backorder(order: Order) -> list[str]:
    if not order.backorder:
        return []
    return ["On backorder", *(f"{sku}: {plural(quantity, 'unit')}" for sku, quantity in order.backorder.items())]


def render_quote(quote: Quote) -> str:
    """Return the quote as text: header with its status and last valid day, one row per line, then totals."""
    title = f"Quote {quote.number}" if quote.number else "Quote"
    header = [title, f"Date: {quote.quote_date.isoformat()}", f"Status: {quote.status.value}"]
    if quote.valid_until is not None:
        header.append(f"Valid until: {quote.valid_until.isoformat()}")
    header.append(bill_to(quote.customer))
    return join_sections(
        [
            header,
            [item_row(item) for item in quote.line_items],
            summary_rows(quote.totals, quote.customer, quote.coupon, quote.tax_table),
        ]
    )


def render_parcels(parcels: Iterable[Parcel]) -> str:
    """Return parcels as a table of their contents and weight, with the number of parcels at the end."""
    parcels = list(parcels)
    rows = [
        [str(number), ", ".join(f"{quantity} x {sku}" for sku, quantity in parcel.items), f"{parcel.weight_grams} g"]
        for number, parcel in enumerate(parcels, start=1)
    ]
    table = text_table(["Parcel", "Contents", "Weight"], rows, right_aligned={2}) if rows else ["Nothing to pack"]
    return join_sections([["Parcels"], table, [plural(len(parcels), "parcel")]])


def render_order_history(order: Order, today: date) -> str:
    """Return the life of an order as a table: each status, the day it started and how many days the order stayed in it.

    The current status is counted up to today.
    """
    rows = [
        [change.status.value, change.changed_on.isoformat(), str(order.days_in_status(change.status, today))]
        for change in order.history
    ]
    title = f"History of order {order.number}" if order.number else "History of order"
    return join_sections([[title], text_table(["Status", "Since", "Days"], rows, right_aligned={2})])


class OrderStatus(Enum):
    """Where an order is in its life.

    A new order is a DRAFT. Confirming it makes it CONFIRMED. Shipping some of
    its goods makes it PARTLY_SHIPPED, and shipping all of them makes it
    SHIPPED. A DRAFT or CONFIRMED order can be CANCELLED.
    """

    DRAFT = "draft"
    CONFIRMED = "confirmed"
    PARTLY_SHIPPED = "partly shipped"
    SHIPPED = "shipped"
    CANCELLED = "cancelled"

    @property
    def is_final(self) -> bool:
        """True when no further change is possible."""
        return not ALLOWED_CHANGES[self]

    @property
    def accepts_shipments(self) -> bool:
        """True when goods can ship: the order is confirmed or partly shipped."""
        return self in (OrderStatus.CONFIRMED, OrderStatus.PARTLY_SHIPPED)

    @property
    def accepts_edits(self) -> bool:
        """True while lines and the coupon can change: the order is a draft."""
        return self is OrderStatus.DRAFT

    @property
    def description(self) -> str:
        """What the status means, in a sentence for staff and customers."""
        return STATUS_DESCRIPTIONS[self]


ALLOWED_CHANGES = {
    OrderStatus.DRAFT: {OrderStatus.CONFIRMED, OrderStatus.CANCELLED},
    OrderStatus.CONFIRMED: {OrderStatus.PARTLY_SHIPPED, OrderStatus.SHIPPED, OrderStatus.CANCELLED},
    OrderStatus.PARTLY_SHIPPED: {OrderStatus.PARTLY_SHIPPED, OrderStatus.SHIPPED},
    OrderStatus.SHIPPED: set(),
    OrderStatus.CANCELLED: set(),
}


STATUS_DESCRIPTIONS = {
    OrderStatus.DRAFT: "The customer can still change the order.",
    OrderStatus.CONFIRMED: "The order is checked and frozen. Nothing has shipped.",
    OrderStatus.PARTLY_SHIPPED: "Some goods have shipped. The rest is on backorder.",
    OrderStatus.SHIPPED: "Everything that was ordered has shipped, or was cancelled with the backorder.",
    OrderStatus.CANCELLED: "The order was cancelled. Nothing more happens to it.",
}


@dataclass(frozen=True)
class StatusChange:
    """An order moved to a status on a day."""

    status: OrderStatus
    changed_on: date


def can_change(current: OrderStatus, new: OrderStatus) -> bool:
    """Return True if an order may change from current to new."""
    return new in ALLOWED_CHANGES[current]


def next_statuses(current: OrderStatus) -> tuple[OrderStatus, ...]:
    """Return the statuses an order may change to from current, in the order of OrderStatus."""
    return tuple(status for status in OrderStatus if can_change(current, status))


def require_change(current: OrderStatus, new: OrderStatus) -> None:
    """Raise OrderError if an order may not change from current to new."""
    if not can_change(current, new):
        raise OrderError(f"an order that is {current.value} cannot become {new.value}")


def days_in_status(history: tuple[StatusChange, ...], status: OrderStatus, today: date) -> int:
    """Return how many days an order spent in a status, counting up to today for the status it is in now.

    An order that was never in the status has spent zero days. When the order
    enters a status more than once, as a partly shipped order does, the days
    of every stay add up.
    """
    total = 0
    for index, change in enumerate(history):
        if change.status is not status:
            continue
        left = history[index + 1].changed_on if index + 1 < len(history) else today
        total += max((left - change.changed_on).days, 0)
    return total


class QuoteStatus(Enum):
    """Where a quote is in its life.

    A new quote is a DRAFT. Sending it makes it SENT. The customer then
    accepts it, which makes it ACCEPTED, or declines it, which makes it
    DECLINED. A SENT quote that is not accepted by its last valid day is
    EXPIRED.
    """

    DRAFT = "draft"
    SENT = "sent"
    ACCEPTED = "accepted"
    DECLINED = "declined"
    EXPIRED = "expired"


QUOTE_CHANGES = {
    QuoteStatus.DRAFT: {QuoteStatus.SENT},
    QuoteStatus.SENT: {QuoteStatus.ACCEPTED, QuoteStatus.DECLINED, QuoteStatus.EXPIRED},
    QuoteStatus.ACCEPTED: set(),
    QuoteStatus.DECLINED: set(),
    QuoteStatus.EXPIRED: set(),
}


def require_quote_change(current: QuoteStatus, new: QuoteStatus) -> None:
    """Raise OrderError if a quote may not change from current to new."""
    if new not in QUOTE_CHANGES[current]:
        raise OrderError(f"a quote that is {current.value} cannot become {new.value}")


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


# An order has at most this many lines, and a line at most this many units.
MAX_LINES = 100


MAX_LINE_QUANTITY = 9999


ERROR = "error"


WARNING = "warning"


CREDIT_LIMIT_CODE = "credit_limit"


@dataclass(frozen=True)
class OrderProblem:
    """Something wrong with an order, or something worth a second look.

    An error stops the order from being confirmed. A warning does not.
    code names the check, so programs can react to it.
    """

    severity: str
    code: str
    message: str

    @property
    def is_error(self) -> bool:
        return self.severity == ERROR


def validate_order(order: "Order", outstanding: Decimal = ZERO) -> None:
    """Raise if the order cannot be confirmed.

    An order needs at least one line, and at most MAX_LINES. Every line needs a
    SKU, because shipments name goods by SKU, and at most MAX_LINE_QUANTITY
    units. Lines of a SKU that is sold in multiples or from a minimum quantity
    must follow that rule for the total quantity of the SKU. The total of the
    order may not be above the credit limit of its customer, together with
    what the customer already owes.

    Raises:
        OrderError: If a check about the lines fails. The message is that of the first error of order_problems.
        CreditLimitError: If the total is above the credit limit.
    """
    errors = [problem for problem in order_problems(order) if problem.is_error and problem.code != CREDIT_LIMIT_CODE]
    if errors:
        raise OrderError(errors[0].message)
    check_new_order(order.customer, order.total, outstanding)


def order_problems(order: "Order", outstanding: Decimal = ZERO) -> tuple[OrderProblem, ...]:
    """Return every problem of an order, errors first in the order they are checked, then warnings.

    Unlike validate_order, it does not stop at the first one. Staff use it to
    fix an order in one go. The credit limit shows as an error code
    "credit_limit" when the order is over the limit, and as a warning when it
    is at 80 percent of the limit or more.
    """
    problems = [*_line_errors(order), *_quantity_errors(order), *_credit_problems(order, outstanding), *_line_warnings(order)]
    return tuple(sorted(problems, key=lambda problem: not problem.is_error))


def _line_errors(order: "Order") -> list[OrderProblem]:
    problems = []
    if not order.line_items:
        problems.append(OrderProblem(ERROR, "no_lines", "an order needs at least one line"))
    if len(order.line_items) > MAX_LINES:
        problems.append(OrderProblem(ERROR, "too_many_lines", f"an order has at most {MAX_LINES} lines, got {len(order.line_items)}"))
    for line in order.line_items:
        if not line.sku:
            problems.append(OrderProblem(ERROR, "no_sku", f"line {line.description!r} has no SKU"))
        if line.quantity > MAX_LINE_QUANTITY:
            problems.append(OrderProblem(ERROR, "too_many_units", f"line {line.description!r} has more than {MAX_LINE_QUANTITY} units"))
    return problems


def _quantity_errors(order: "Order") -> list[OrderProblem]:
    problems = []
    for sku, product in order.known_products.items():
        problem = product.quantity_problem(order.quantity_of(sku))
        if problem:
            problems.append(OrderProblem(ERROR, "quantity_rule", problem))
    return problems


def _credit_problems(order: "Order", outstanding: Decimal) -> list[OrderProblem]:
    check = credit_check(order.customer, order.total, outstanding)
    if check.status == "over":
        return [OrderProblem(ERROR, CREDIT_LIMIT_CODE, f"exposure {check.exposure} is above the credit limit {check.limit}")]
    if check.status == "warning":
        return [OrderProblem(WARNING, "credit_warning", f"order uses {check.utilization * 100:.0f} percent of the credit limit")]
    return []


def _line_warnings(order: "Order") -> list[OrderProblem]:
    problems = []
    seen: set[str] = set()
    reported: set[str] = set()
    for line in order.line_items:
        if line.sku and line.sku in seen and line.sku not in reported:
            problems.append(OrderProblem(WARNING, "split_sku", f"SKU {line.sku} is on more than one line; merge the lines"))
            reported.add(line.sku)
        seen.add(line.sku)
        if line.is_free:
            problems.append(OrderProblem(WARNING, "free_line", f"line {line.description!r} is free"))
    return problems


def shipment_problem(order: "Order", sku: str, quantity: int) -> str | None:
    """Return why a shipment of a SKU could not ship now, or None when it could.

    The check does not ship anything. It tells staff in advance what ship would refuse.
    """
    if not order.status.accepts_shipments:
        return f"an order that is {order.status.value} cannot ship"
    key = sku.strip().upper()
    waiting = order.backorder.get(key, 0)
    if key not in order.quantities():
        return f"order has no SKU {key}"
    if quantity <= 0:
        return "quantity must be positive"
    if quantity > waiting:
        return f"cannot ship {quantity} of {key}, only {waiting} on backorder"
    return None


def nearest_allowed_quantity(minimum: int, multiple: int, wanted: int) -> int:
    """Return the smallest quantity from wanted up that follows the order rules of a product.

    The result is at least the minimum quantity and a multiple of the order multiple.
    """
    quantity = max(wanted, minimum)
    remainder = quantity % multiple
    return quantity if not remainder else quantity + multiple - remainder


def problem_counts(problems: Iterable[OrderProblem]) -> dict[str, int]:
    """Count problems by severity: the number of errors and of warnings. Both keys are always in the result."""
    counts = {ERROR: 0, WARNING: 0}
    for problem in problems:
        counts[problem.severity] += 1
    return counts


ORDER_NUMBER_WIDTH = 2


def invoice_shipped(order: "Order", fulfillment: Fulfillment, on: date) -> Invoice:
    """Build the invoice for goods that shipped and no invoice has billed.

    The invoice copies the order lines, with the quantities that shipped. When
    several order lines share a SKU, earlier lines are billed first. When the
    order has shipping rates, a shipping line follows the goods. The
    fulfillment is marked as invoiced after the invoice is built.

    Raises:
        OrderError: If nothing shipped is left to bill, or the goods are too
            heavy for one parcel.
        CouponError: If the order coupon is expired on the invoice date.
    """
    to_bill = fulfillment.uninvoiced
    if not to_bill:
        raise OrderError("no shipped goods are left to invoice")
    bills_whole_order = not fulfillment.invoice_count and fulfillment.is_complete and not fulfillment.cancelled
    invoice = Invoice(
        order.customer,
        issue_date=on,
        number=format_number(f"{order.number}-" if order.number else "INV-", fulfillment.invoice_count + 1, ORDER_NUMBER_WIDTH),
        tax_table=order.tax_table,
        purchase_order=order.purchase_order,
    )
    lines = _billable_lines(order, fulfillment, to_bill)
    for line in lines:
        invoice.add(line)
    if bills_whole_order and order.coupon is not None:
        invoice.apply_coupon(order.coupon)
    shipping = _shipping_line(order, invoice, lines)
    if shipping is not None:
        invoice.add(shipping)
    fulfillment.mark_invoiced()
    order.remember_invoice(invoice)
    return invoice


def _billable_lines(order: "Order", fulfillment: Fulfillment, to_bill: dict[str, int]) -> list[LineItem]:
    """Cut the order lines down to the units to bill, skipping units billed before."""
    to_skip = {sku: fulfillment.invoiced_quantity(sku) for sku in to_bill}
    remaining = dict(to_bill)
    billable = []
    for line in order.line_items:
        if line.sku not in remaining:
            continue
        skipped = min(to_skip[line.sku], line.quantity)
        to_skip[line.sku] -= skipped
        quantity = min(line.quantity - skipped, remaining[line.sku])
        remaining[line.sku] -= quantity
        if quantity:
            billable.append(line.with_quantity(quantity))
    return billable


def _shipping_line(order: "Order", invoice: Invoice, lines: list[LineItem]) -> LineItem | None:
    """Return the shipping line for the goods on the invoice, or None when shipping is free or not charged."""
    rates = order.shipping_rates
    if rates is None:
        return None
    weight = sum(line.total_weight_grams for line in lines)
    charge = rates.charge(weight, invoice.totals.net, order.customer.address.country)
    if not charge:
        return None
    return LineItem("Shipping", charge, 1, TaxCategory.STANDARD, SHIPPING_SKU)


@dataclass(frozen=True)
class BillingProgress:
    """How far an order is billed, by the price of its lines before discounts and tax.

    ordered is everything ordered. cancelled is the part of it that was cancelled
    with the backorder. The rest is shipped or waiting to ship, and what has
    shipped is invoiced or not yet invoiced.
    """

    ordered: Decimal
    cancelled: Decimal
    backordered: Decimal
    shipped_not_invoiced: Decimal
    invoiced: Decimal

    @property
    def to_bill(self) -> Decimal:
        """What will still be billed if the backorder ships: everything not invoiced and not cancelled."""
        return self.shipped_not_invoiced + self.backordered


def billing_progress(order: "Order", fulfillment: Fulfillment) -> BillingProgress:
    """Work out how much of an order is cancelled, waiting to ship, shipped but not invoiced, and invoiced."""
    ordered_units = quantities_by_sku(order.line_items)
    invoiced_units = {sku: fulfillment.invoiced_quantity(sku) for sku in ordered_units}
    return BillingProgress(
        ordered=_value(order, ordered_units),
        cancelled=_value(order, fulfillment.cancelled),
        backordered=_value(order, fulfillment.backorder),
        shipped_not_invoiced=_value(order, fulfillment.uninvoiced),
        invoiced=_value(order, invoiced_units),
    )


def _value(order: "Order", units: dict[str, int]) -> Decimal:
    """Return the line price of some units, taking them from the earliest lines of each SKU first."""
    remaining = dict(units)
    values = []
    for line in order.line_items:
        quantity = min(line.quantity, remaining.get(line.sku, 0))
        if quantity:
            remaining[line.sku] -= quantity
            values.append(line.with_quantity(quantity).total)
    return sum_amounts(values) if values else ZERO


@dataclass(frozen=True)
class ShipmentBilling:
    """The part of one shipment that no invoice has billed yet, with its line price before discounts and tax."""

    sku: str
    shipped_on: date
    quantity: int
    value: Decimal


def uninvoiced_by_shipment(order: "Order", fulfillment: Fulfillment) -> tuple[ShipmentBilling, ...]:
    """List the shipped goods that wait for an invoice, shipment by shipment, in the order shipped.

    The units that earlier invoices billed are the earliest shipped units of
    each SKU. The units that wait come after them, and each is priced at the
    unit price of the order line it falls on, counting the lines of the SKU
    in order. Nothing is changed.
    """
    pool = {sku: fulfillment.invoiced_quantity(sku) for sku in quantities_by_sku(order.line_items)}
    offset = dict(pool)
    prices = _unit_prices_in_order(order)
    waiting = []
    for shipment in fulfillment.shipments:
        skipped = min(pool.get(shipment.sku, 0), shipment.quantity)
        pool[shipment.sku] = pool.get(shipment.sku, 0) - skipped
        left = shipment.quantity - skipped
        if left:
            start = offset.get(shipment.sku, 0)
            waiting.append(ShipmentBilling(shipment.sku, shipment.shipped_on, left, _price_units(prices, shipment.sku, start, left)))
            offset[shipment.sku] = start + left
    return tuple(waiting)


def _unit_prices_in_order(order: "Order") -> dict[str, list[tuple[int, Decimal]]]:
    prices: dict[str, list[tuple[int, Decimal]]] = {}
    for line in order.line_items:
        prices.setdefault(line.sku, []).append((line.quantity, line.unit_price))
    return prices


def _price_units(prices: dict[str, list[tuple[int, Decimal]]], sku: str, start: int, quantity: int) -> Decimal:
    """Return the price of quantity units of a SKU, from the unit at position start, over the lines of the SKU in order."""
    total = ZERO
    needed = quantity
    position = 0
    for line_quantity, unit_price in prices.get(sku, []):
        first = max(start - position, 0)
        take = min(max(line_quantity - first, 0), needed)
        total += unit_price * take
        needed -= take
        position += line_quantity
        if not needed:
            break
    return rnd(total)


class Order:
    """An order of one customer.

    An order starts as a draft. While it is a draft, lines and a coupon can
    change. confirm() checks the order and freezes it. Goods then ship in one
    or more shipments, and invoice_shipped() bills what has shipped.

    Totals follow the invoice rules: line totals, tier discount, coupon, then
    tax on what is left.

    purchase_order is the customer's order reference. It goes on the
    invoices. With shipping_rates, every invoice carries a shipping charge for
    the goods it bills.
    """

    def __init__(
        self,
        customer: Customer,
        *,
        order_date: date | None = None,
        number: str = "",
        tax_table: TaxTable = DEFAULT_TAX_TABLE,
        purchase_order: str = "",
        notes: str = "",
        shipping_rates: ShippingRates | None = None,
    ) -> None:
        tax_rates_for(customer, tax_table)  # fail now, not when totals are first read
        self._c = customer
        self._order_date = order_date or date.today()
        self._num = number.strip()
        self._tt = tax_table
        self._purchase_order = purchase_order.strip()
        self._notes = notes.strip()
        self._shipping_rates = shipping_rates
        self._ls = LineList("order")
        self._prods: dict[str, Product] = {}
        self._cp: Coupon | None = None
        self._status = OrderStatus.DRAFT
        self._history = [StatusChange(OrderStatus.DRAFT, self._order_date)]
        self._cancel_reason = ""
        self._fulfillment: Fulfillment | None = None
        self._invs: list[Invoice] = []

    @property
    def customer(self) -> Customer:
        return self._c

    @property
    def order_date(self) -> date:
        return self._order_date

    @property
    def number(self) -> str:
        return self._num

    @property
    def tax_table(self) -> TaxTable:
        return self._tt

    @property
    def purchase_order(self) -> str:
        return self._purchase_order

    @property
    def notes(self) -> str:
        return self._notes

    @property
    def shipping_rates(self) -> ShippingRates | None:
        return self._shipping_rates

    @property
    def status(self) -> OrderStatus:
        return self._status

    @property
    def cancel_reason(self) -> str:
        """Why the order was cancelled. Empty unless it is cancelled with a reason."""
        return self._cancel_reason

    def add(self, line_item: LineItem) -> None:
        """Add a line. Raise OrderError unless the order is a draft."""
        self._require_draft()
        self._ls.add(line_item)

    def add_product(self, product: Product, quantity: int, price_list: PriceList | None = None) -> LineItem:
        """Add a line for a catalog product and return it.

        The price list may give a lower price for the quantity ordered.
        Raise OrderError unless the order is a draft, or if the product is no
        longer sold. The quantity rules of the product are checked when the
        order is confirmed.
        """
        self._require_draft()
        if not product.active:
            raise OrderError(f"product {product.sku} is no longer sold")
        line = self._ls.add_product(product, quantity, price_list, self._order_date)
        self._prods[product.sku] = product
        return line

    def fix_quantities(self) -> dict[str, tuple[int, int]]:
        """Raise the quantities of lines to what the order rules of their products allow, and say what changed.

        A SKU whose total quantity breaks a rule gets its first line raised
        to the nearest allowed total. Returns the old and the new total
        quantity of each SKU that changed. Raise OrderError unless the order is a draft.
        """
        self._require_draft()
        changed = {}
        for sku, product in self._prods.items():
            old = self.quantity_of(sku)
            new = nearest_allowed_quantity(product.min_order_quantity, product.order_multiple, old)
            if new != old:
                first = self._ls.find(sku)[0]
                self._ls.replace(first, first.with_quantity(first.quantity + new - old))
                changed[sku] = (old, new)
        return changed

    def update_quantity(self, sku: str, quantity: int) -> LineItem:
        """Change the quantity of the one line with this SKU and return the new line.

        Raise OrderError unless the order is a draft, and InvoicingError if
        the order has no line or more than one line with the SKU.
        """
        self._require_draft()
        found = self._ls.find(normalize_sku(sku))
        if len(found) != 1:
            raise OrderError(f"order has {len(found)} lines with SKU {normalize_sku(sku)}, expected one")
        replacement = found[0].with_quantity(quantity)
        self._ls.replace(found[0], replacement)
        return replacement

    def remove_sku(self, sku: str) -> int:
        """Remove every line of a SKU and return how many lines went. Raise OrderError unless the order is a draft."""
        self._require_draft()
        key = sku.strip().upper()
        self._prods.pop(key, None)
        return self._ls.remove_sku(key)

    def skus(self) -> tuple[str, ...]:
        """The SKUs on the order, each once, in the order they first appear."""
        return self._ls.skus()

    def merge_duplicate_lines(self) -> None:
        """Join lines that differ only in quantity. Raise OrderError unless the order is a draft."""
        self._require_draft()
        self._ls.merge_duplicates()

    @property
    def known_products(self) -> Mapping[str, Product]:
        """The catalog products added with add_product, by SKU. Their quantity rules are checked on confirm."""
        return dict(self._prods)

    def quantities(self) -> dict[str, int]:
        """Return the ordered units per SKU, in the order the SKUs first appear."""
        return quantities_by_sku(self.line_items)

    def shipment_problem(self, sku: str, quantity: int) -> str | None:
        """Return why a shipment would be refused, or None when ship would accept it. Nothing ships."""
        return shipment_problem(self, sku, quantity)

    def quantity_of(self, sku: str) -> int:
        """Return how many units of a SKU the order holds, over all its lines."""
        return self._ls.quantity_of(sku.strip().upper())

    @property
    def largest_line(self) -> LineItem | None:
        """The line with the highest total, the first one on a tie, or None for an order without lines."""
        return self._ls.largest()

    @property
    def total_weight_grams(self) -> int:
        """Weight of all ordered units. Lines without a known weight count as zero."""
        return self._ls.total_weight_grams

    def promised_date(self, lead_business_days: int, calendar: HolidayCalendar | None = None) -> date:
        """Return the day goods are promised: the order day plus a number of business days.

        With a holiday calendar, public holidays do not count as business days.
        """
        if calendar is not None:
            return calendar.add_business_days(self._order_date, lead_business_days)
        return add_business_days(self._order_date, lead_business_days)

    def remove(self, line_item: LineItem) -> None:
        """Remove the first line equal to line_item.

        Raise OrderError unless the order is a draft, and InvoicingError if there is no such line.
        """
        self._require_draft()
        self._ls.remove(line_item)

    @property
    def line_items(self) -> tuple[LineItem, ...]:
        return self._ls.items

    def apply_coupon(self, coupon: Coupon) -> None:
        """Attach a coupon. Raise CouponError if it is expired or a coupon is already applied."""
        self._require_draft()
        self._cp = attach_coupon(self._cp, coupon, self._order_date, self._c)

    def remove_coupon(self) -> None:
        self._require_draft()
        self._cp = None

    @property
    def coupon(self) -> Coupon | None:
        return self._cp

    @property
    def totals(self) -> InvoiceTotals:
        items = self.line_items
        cu = self._c
        cp = self._cp
        tt = self._tt
        dt = self._order_date
        gross = ZERO
        for l in items:
            gross += rnd(l.unit_price * l.quantity)
        if cu is None:
            rt3 = ZERO
        elif cu.tier is CustomerTier.GOLD:
            rt3 = Decimal("0.10")
        elif cu.tier is CustomerTier.SILVER:
            rt3 = Decimal("0.05")
        else:
            rt3 = ZERO
        disc1 = rnd(gross * rt3)
        disc2 = ZERO
        if cp is not None:
            a = gross - disc1
            if a >= cp.minimum_subtotal:
                if cp.percent_off is not None:
                    disc2 = rnd(a * cp.percent_off / HUNDRED)
                else:
                    disc2 = rnd(min(cp.amount_off, a))
                if cp.max_discount is not None:
                    disc2 = min(disc2, cp.max_discount)
        netto = gross - disc1 - disc2
        res = []
        if cu is not None and not cu.tax_exempt and not tt.is_reverse_charge(cu):
            rts = tt.rates_for(cu.address, dt)
            sums = {}
            for c2 in TaxCategory:
                t = ZERO
                has = False
                for l in items:
                    if l.tax_category is c2:
                        t += rnd(l.unit_price * l.quantity)
                        has = True
                if has:
                    sums[c2] = t
            zr_amt = sums.pop(TaxCategory.ZERO, ZERO)
            taxable_sum = ZERO
            for c2 in sums:
                taxable_sum += sums[c2]
            if taxable_sum != 0:
                netto2 = netto - zr_amt
                rest = netto2
                cats = list(sums)
                for n in range(len(cats)):
                    c2 = cats[n]
                    if n == len(cats) - 1:
                        basis = rest
                    else:
                        basis = rnd(netto2 * sums[c2] / taxable_sum)
                        rest = rest - basis
                    if c2 is TaxCategory.STANDARD:
                        p = rts.standard
                    elif c2 is TaxCategory.REDUCED:
                        p = rts.reduced
                    else:
                        p = ZERO
                    if p > 0:
                        res.append(TaxLine(c2, p, basis, (basis * p).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)))
        res3 = InvoiceTotals(gross, disc1, disc2, tuple(res))
        return res3

    @property
    def total(self) -> Decimal:
        """Amount the customer pays for the whole order, after discounts and tax."""
        return self.totals.total

    def credit_check(self, outstanding: Decimal = ZERO) -> CreditCheck:
        """Return how this order uses the credit of its customer.

        outstanding is what the customer already owes on other orders and invoices.
        """
        return credit_check(self._c, self.total, outstanding)

    def confirm(self, *, outstanding: Decimal = ZERO, on: date | None = None) -> None:
        """Check the order and freeze it.

        outstanding is what the customer already owes. It counts against the credit limit.
        Raise OrderError if the order is invalid or not a draft, and
        CreditLimitError if the total and outstanding are above the credit limit of the customer.
        """
        require_change(self._status, OrderStatus.CONFIRMED)
        self._val(outstanding)
        self._change_status(OrderStatus.CONFIRMED, on)
        self._fulfillment = Fulfillment(quantities_by_sku(self.line_items))

    def cancel(self, reason: str = "", on: date | None = None) -> None:
        """Cancel a draft or confirmed order. Raise OrderError once goods have shipped."""
        require_change(self._status, OrderStatus.CANCELLED)
        self._change_status(OrderStatus.CANCELLED, on)
        self._cancel_reason = reason.strip()

    def ship(self, sku: str, quantity: int, on: date, tracking: str = "") -> Shipment:
        """Ship goods of a confirmed order and return the shipment.

        The order becomes SHIPPED when the last unit ships and PARTLY_SHIPPED before.
        tracking is the parcel number of the carrier, if there is one.

        Raises:
            OrderError: If the order is not confirmed, the SKU is not in the
                order, or the quantity is more than what is on backorder.
        """
        return self._shp("one", sku, quantity, on, tracking)

    def ship_available(self, stock: Mapping[str, int], on: date) -> tuple[Shipment, ...]:
        """Ship what the stock allows of every SKU on backorder, and return the shipments.

        stock maps a SKU to the units in the warehouse. Goods without stock stay on backorder.
        """
        return self._shp("stock", None, 0, on, "", stock)

    def ship_from_stock(self, stock: Stock, on: date) -> tuple[Shipment, ...]:
        """Ship what the warehouse has of the goods on backorder, and take the units out of the stock.

        Units that are reserved for other orders are not available and do not ship.
        """
        shipments = self.ship_available(stock.available_units(), on)
        for shipment in shipments:
            stock.take(shipment.sku, shipment.quantity)
        return shipments

    def close_backorder(self) -> dict[str, int]:
        """Cancel the goods that did not ship, and return them per SKU.

        The order becomes SHIPPED. Raise OrderError if nothing has shipped yet.
        """
        return self._shp("close")

    def _shp(self, kind, sku=None, qty=0, on=None, tracking="", stock=None):
        f = self._require_fulfillment()
        if kind == "one":
            sh = Shipment(sku, qty, on, tracking=tracking)
            if sh.sku not in f._ordered:
                raise OrderError(f"order has no SKU {sh.sku}")
            wait = f.backorder.get(sh.sku, 0)
            if sh.quantity > wait:
                raise OrderError(f"cannot ship {sh.quantity} of {sh.sku}, only {wait} on backorder")
            f._shipments.append(sh)
            res = sh
        elif kind == "stock":
            have = {k.strip().upper(): n for k, n in stock.items()}
            made = []
            for k, w in f.backorder.items():
                n = min(w, max(have.get(k, 0), 0))
                if n:
                    sh = Shipment(k, n, on)
                    f._shipments.append(sh)
                    made.append(sh)
            res = tuple(made)
            if not res:
                return res
        elif kind == "close":
            if not f.is_started:
                raise OrderError("an order that has not shipped cannot close its backorder")
            res = f.backorder
            for k, n in res.items():
                f._cancelled[k] = f._cancelled.get(k, 0) + n
            on = f.last_shipped_on
        else:
            raise ValueError(kind)
        new = OrderStatus.SHIPPED if f.is_complete else OrderStatus.PARTLY_SHIPPED
        if new is not self._status:
            self._change_status(new, on)
        return res

    def picking_list(self, catalog: Catalog) -> dict[str, int]:
        """Return the units to pick for the goods on backorder, per SKU, sorted by SKU.

        A bundle in the catalog is picked as its components. Raise
        UnknownProductError if a SKU on backorder is not in the catalog.
        """
        picks: dict[str, int] = {}
        for sku, quantity in self.backorder.items():
            catalog.get(sku)
            wanted = catalog.bundle(sku).expand(quantity) if _is_bundle(catalog, sku) else {sku: quantity}
            for pick_sku, pick_quantity in wanted.items():
                picks[pick_sku] = picks.get(pick_sku, 0) + pick_quantity
        return dict(sorted(picks.items()))

    @property
    def shipments(self) -> tuple[Shipment, ...]:
        """The shipments so far, in the order they were made."""
        return self._fulfillment.shipments if self._fulfillment else ()

    @property
    def backorder(self) -> dict[str, int]:
        """Units still to ship per SKU. Empty for a draft order."""
        return self._fulfillment.backorder if self._fulfillment else {}

    def invoice_shipped(self, on: date) -> Invoice:
        """Return an invoice for the shipped lines that no invoice has billed yet.

        The invoice is dated on. It carries the order coupon only when it bills the whole order.

        Raises:
            OrderError: If nothing shipped is left to bill.
            CouponError: If the order coupon is expired on the invoice date.
        """
        return invoice_shipped(self, self._require_fulfillment(), on)

    def billing_progress(self) -> BillingProgress:
        """Return how much of the order is invoiced, shipped but not invoiced, waiting to ship, and cancelled.

        The values are line prices before discounts and tax. A draft order has
        shipped nothing, so everything is on backorder.
        """
        if self._fulfillment is None:
            ordered = sum((line.total for line in self.line_items), Decimal("0.00"))
            return BillingProgress(ordered, ZERO, ordered, ZERO, ZERO)
        return billing_progress(self, self._fulfillment)

    @property
    def fraction_shipped(self) -> Decimal:
        """The share of the ordered units that has shipped, from 0 to 1. Zero for a draft order."""
        return self._fulfillment.fraction_shipped() if self._fulfillment else Decimal("0.0000")

    def shipping_days(self) -> tuple[date, ...]:
        """The days on which something shipped, earliest first. Empty for a draft order."""
        return self._fulfillment.shipping_days() if self._fulfillment else ()

    def units_shipped_on(self, day: date) -> int:
        """How many units shipped on a day."""
        return self._fulfillment.units_shipped_on(day) if self._fulfillment else 0

    def uninvoiced_shipments(self) -> tuple[ShipmentBilling, ...]:
        """List the shipped goods that no invoice has billed, shipment by shipment. Nothing is changed.

        Staff use it to decide which shipments to bill. Empty for a draft order.
        """
        if self._fulfillment is None:
            return ()
        return uninvoiced_by_shipment(self, self._fulfillment)

    def delivery_performance(self, lead_business_days: int, calendar: HolidayCalendar | None = None) -> "DeliveryPerformance":
        """Compare the shipments with the promised day: the order date plus a number of business days.

        Goods on backorder count as late once the promised day is over, which
        callers decide with the day they ask on.
        """
        promised = self.promised_date(lead_business_days, calendar)
        shipped = self.shipments
        late = [shipment for shipment in shipped if shipment.shipped_on > promised]
        delays = [(shipment.shipped_on - promised).days for shipment in late]
        return DeliveryPerformance(promised, len(shipped) - len(late), len(late), max(delays, default=0))

    @property
    def history(self) -> tuple[StatusChange, ...]:
        """Every status the order has been in, with the day it entered it, in order. The first entry is the draft."""
        return tuple(self._history)

    def days_in_status(self, status: OrderStatus, today: date) -> int:
        """Return how many days the order spent in a status, counting up to today for the status it is in now."""
        return days_in_status(self.history, status, today)

    def problems(self, outstanding: Decimal = ZERO) -> tuple[OrderProblem, ...]:
        """Return everything that is wrong with the order, or worth a look, without raising.

        Errors would stop confirm. Warnings would not. outstanding is what the customer already owes.
        """
        return order_problems(self, outstanding)

    def problem_counts(self, outstanding: Decimal = ZERO) -> dict[str, int]:
        """Return how many errors and warnings the order has, as {"error": 1, "warning": 0}."""
        return problem_counts(self.problems(outstanding))

    def parcels(self, max_grams: int = DEFAULT_SHIPPING_RATES.heaviest_parcel_grams) -> tuple[Parcel, ...]:
        """Pack the goods on backorder into parcels of at most max_grams each.

        The heaviest units go first. Raise OrderError if one unit is heavier than max_grams.
        """
        weights = {line.sku: line.weight_grams for line in self.line_items}
        return split_into_parcels(self.backorder, weights, max_grams)

    def shipping_quote(self, rates: ShippingRates | None = None) -> tuple[Decimal, tuple[Parcel, ...]]:
        """Return what shipping the goods on backorder would cost, and how they are packed.

        Rates default to the shipping rates of the order, else to the default rates.
        Free shipping looks at the net of the goods on backorder.
        """
        used = rates or self._shipping_rates or DEFAULT_SHIPPING_RATES
        weights = {line.sku: line.weight_grams for line in self.line_items}
        net = _calc_inv(self._backorder_lines(), self._c, None, self._tt, self._order_date).net
        return shipping_quote(self.backorder, weights, net, self._c.address.country, used)

    def _backorder_lines(self) -> list[LineItem]:
        remaining = dict(self.backorder)
        lines = []
        for line in self.line_items:
            quantity = min(line.quantity, remaining.get(line.sku, 0))
            if quantity:
                remaining[line.sku] -= quantity
                lines.append(line.with_quantity(quantity))
        return lines

    def proforma_invoice(self, on: date) -> Invoice:
        """Return a draft invoice of the whole order, dated on, that does not change the order.

        Customers use it to pay in advance. It carries the order coupon and
        has the number PRO- plus the order number. Nothing counts as shipped
        or invoiced because of it.

        Raise CouponError if the order coupon is expired on the day.
        """
        invoice = Invoice(
            self._c,
            issue_date=on,
            number=f"PRO-{self._num}" if self._num else "PRO",
            tax_table=self._tt,
            purchase_order=self._purchase_order,
        )
        for line in self.line_items:
            invoice.add(line)
        if self._cp is not None:
            invoice.apply_coupon(self._cp)
        return invoice

    def to_dict(self) -> dict[str, object]:
        """Return the order as a dict of plain values: customer, lines, coupon text, references and status.

        Shipments and invoices are not part of it. from_dict makes a draft from it.
        """
        return {
            "number": self._num,
            "order_date": self._order_date.isoformat(),
            "customer": self._c.to_dict(),
            "lines": [line.to_dict() for line in self.line_items],
            "coupon": self._cp.describe() if self._cp else None,
            "purchase_order": self._purchase_order,
            "notes": self._notes,
            "status": self._status.value,
        }

    @classmethod
    def from_dict(cls, data: dict[str, object], tax_table: TaxTable = DEFAULT_TAX_TABLE) -> "Order":
        """Make a draft order from the dict that to_dict gives, whatever status the dict has.

        Raises:
            ValueError: If the customer or the order date is missing, or a value is not valid.
        """
        if "customer" not in data or "order_date" not in data:
            raise ValueError("order is missing customer or order_date")
        order = cls(
            Customer.from_dict(data["customer"]),
            order_date=date.fromisoformat(str(data["order_date"])),
            number=str(data.get("number", "")),
            tax_table=tax_table,
            purchase_order=str(data.get("purchase_order", "")),
            notes=str(data.get("notes", "")),
        )
        for line in data.get("lines", []):
            order.add(LineItem.from_dict(line))
        if data.get("coupon"):
            order.apply_coupon(Coupon.parse(str(data["coupon"])))
        return order

    def copy_as_draft(self, order_date: date, number: str = "") -> "Order":
        """Return a new draft order with the same customer, lines, coupon and references, for a repeat order.

        The coupon is kept only if it is valid on the new order date.
        """
        reorder = Order(
            self._c,
            order_date=order_date,
            number=number,
            tax_table=self._tt,
            purchase_order=self._purchase_order,
            notes=self._notes,
            shipping_rates=self._shipping_rates,
        )
        for line in self.line_items:
            reorder._ls.add(line)
        reorder._prods.update(self._prods)
        if self._cp is not None and self._cp.is_valid_on(order_date):
            reorder.apply_coupon(self._cp)
        return reorder

    @property
    def invoices(self) -> tuple[Invoice, ...]:
        """The invoices this order has produced, in the order made."""
        return tuple(self._invs)

    def remember_invoice(self, invoice: Invoice) -> None:
        """Keep an invoice that invoice_shipped made. invoice_shipped calls this."""
        self._invs.append(invoice)

    @property
    def invoiced_total(self) -> Decimal:
        """The total of all invoices of this order so far."""
        return sum((invoice.total for invoice in self._invs), Decimal("0.00"))

    def _require_draft(self) -> None:
        if self._status is not OrderStatus.DRAFT:
            raise OrderError(f"an order that is {self._status.value} cannot change")

    def _val(self, outstanding: Decimal = ZERO) -> None:
        errs = [p for p in order_problems(self) if p.is_error and p.code != CREDIT_LIMIT_CODE]
        if errs:
            raise OrderError(errs[0].message)
        check_new_order(self._c, self.total, outstanding)

    def _require_fulfillment(self) -> Fulfillment:
        if self._fulfillment is None or self._status is OrderStatus.CANCELLED:
            raise OrderError(f"an order that is {self._status.value} cannot ship")
        return self._fulfillment

    def _update_status_after_shipping(self, on: date) -> None:
        new = OrderStatus.SHIPPED if self._fulfillment.is_complete else OrderStatus.PARTLY_SHIPPED
        if new is not self._status:
            self._change_status(new, on)

    def _change_status(self, status: OrderStatus, on: date | None) -> None:
        self._status = status
        self._history.append(StatusChange(status, on or self._order_date))


@dataclass(frozen=True)
class DeliveryPerformance:
    """How the shipments of an order compare with the promised day."""

    promised: date
    on_time: int
    late: int
    max_delay_days: int

    @property
    def all_on_time(self) -> bool:
        return self.late == 0


def _is_bundle(catalog: Catalog, sku: str) -> bool:
    return normalize_sku(sku) in {bundle.sku for bundle in catalog.bundles}


class Quote:
    """An offer to a customer, with prices that hold for a number of days.

    A quote has lines and a coupon like an order. It is sent to the customer
    on a day, and is valid for valid_days days from then, the sending day
    included. The customer accepts it while it is valid, and accept() makes
    the order. A quote that was not accepted in time is expired.
    """

    def __init__(
        self,
        customer: Customer,
        *,
        quote_date: date | None = None,
        number: str = "",
        valid_days: int = 30,
        tax_table: TaxTable = DEFAULT_TAX_TABLE,
    ) -> None:
        if valid_days < 1:
            raise OrderError("a quote must be valid for at least one day")
        self._order = Order(customer, order_date=quote_date, number=number, tax_table=tax_table)
        self._valid_days = valid_days
        self._status = QuoteStatus.DRAFT
        self._sent_on: date | None = None
        self._decline_reason = ""

    @property
    def customer(self) -> Customer:
        return self._order.customer

    @property
    def number(self) -> str:
        return self._order.number

    @property
    def tax_table(self) -> TaxTable:
        return self._order.tax_table

    @property
    def quote_date(self) -> date:
        return self._order.order_date

    @property
    def status(self) -> QuoteStatus:
        return self._status

    @property
    def valid_days(self) -> int:
        return self._valid_days

    @property
    def sent_on(self) -> date | None:
        return self._sent_on

    @property
    def valid_until(self) -> date | None:
        """The last day the customer can accept the quote, or None before it is sent."""
        if self._sent_on is None:
            return None
        return self._sent_on + timedelta(days=self._valid_days - 1)

    @property
    def decline_reason(self) -> str:
        return self._decline_reason

    @property
    def line_items(self) -> tuple[LineItem, ...]:
        return self._order.line_items

    @property
    def coupon(self) -> Coupon | None:
        return self._order.coupon

    @property
    def totals(self) -> InvoiceTotals:
        return self._order.totals

    @property
    def total(self) -> Decimal:
        return self._order.total

    def add(self, line_item: LineItem) -> None:
        """Add a line. Raise OrderError unless the quote is a draft."""
        self._require_draft()
        self._order.add(line_item)

    def add_product(self, product: Product, quantity: int, price_list: PriceList | None = None) -> LineItem:
        """Add a line for a catalog product and return it. Raise OrderError unless the quote is a draft."""
        self._require_draft()
        return self._order.add_product(product, quantity, price_list)

    def apply_coupon(self, coupon: Coupon) -> None:
        """Attach a coupon. Raise OrderError unless the quote is a draft, and CouponError as an order does."""
        self._require_draft()
        self._order.apply_coupon(coupon)

    def send(self, on: date) -> None:
        """Send the quote to the customer. It is valid from this day for valid_days days.

        Raise OrderError if the quote is not a draft or has no lines.
        """
        require_quote_change(self._status, QuoteStatus.SENT)
        if not self._order.line_items:
            raise OrderError("a quote needs at least one line before it is sent")
        self._status = QuoteStatus.SENT
        self._sent_on = on

    def accept(self, on: date, *, outstanding: Decimal = ZERO) -> Order:
        """Accept the quote on a day and return the confirmed order with the lines and the coupon of the quote.

        Raises:
            OrderError: If the quote is not sent, or is not valid on the day. A quote that is too late becomes expired.
            CreditLimitError: If the order is above the credit limit of the customer.
        """
        if self._status is QuoteStatus.SENT and on > self.valid_until:
            self._status = QuoteStatus.EXPIRED
            raise OrderError(f"quote expired on {self.valid_until}")
        require_quote_change(self._status, QuoteStatus.ACCEPTED)
        order = self._order.copy_as_draft(on, self.number)
        order.confirm(outstanding=outstanding, on=on)
        self._status = QuoteStatus.ACCEPTED
        return order

    def decline(self, reason: str = "") -> None:
        """Record that the customer declined the quote. Raise OrderError unless the quote is sent."""
        require_quote_change(self._status, QuoteStatus.DECLINED)
        self._status = QuoteStatus.DECLINED
        self._decline_reason = reason.strip()

    def expire_if_late(self, today: date) -> bool:
        """Mark a sent quote as expired when its last valid day has passed. Return True if it did."""
        if self._status is QuoteStatus.SENT and today > self.valid_until:
            self._status = QuoteStatus.EXPIRED
            return True
        return False

    def _require_draft(self) -> None:
        if self._status is not QuoteStatus.DRAFT:
            raise OrderError(f"a quote that is {self._status.value} cannot change")
