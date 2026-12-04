"""The order: what a customer wants to buy, and how it is shipped."""

from collections.abc import Mapping
from dataclasses import dataclass
from datetime import date, timedelta
from decimal import Decimal

from invoicing.catalog.catalog import Catalog, Stock
from invoicing.catalog.price_list import PriceList
from invoicing.catalog.product import Product
from invoicing.catalog.sku import normalize_sku
from invoicing.core.dates import HolidayCalendar, add_business_days
from invoicing.core.errors import OrderError
from invoicing.core.money import ZERO
from invoicing.customers.credit_limit import CreditCheck, credit_check
from invoicing.customers.customer import Customer
from invoicing.discounts.coupons import Coupon, attach_coupon
from invoicing.documents.line_item import LineItem
from invoicing.documents.lines import LineList, quantities_by_sku
from invoicing.documents.totals import InvoiceTotals, calculate_totals
from invoicing.invoices.invoice import Invoice
from invoicing.orders import conversion
from invoicing.orders.fulfillment import (
    DEFAULT_SHIPPING_RATES,
    Fulfillment,
    Parcel,
    Shipment,
    ShippingRates,
    shipping_quote,
    split_into_parcels,
)
from invoicing.orders.status import OrderStatus, QuoteStatus, StatusChange, days_in_status, require_change, require_quote_change
from invoicing.orders.validation import (
    OrderProblem,
    nearest_allowed_quantity,
    order_problems,
    problem_counts,
    shipment_problem,
    validate_order,
)
from invoicing.tax.jurisdictions import DEFAULT_TAX_TABLE
from invoicing.tax.table import TaxTable
from invoicing.tax.taxable import tax_rates_for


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
        self._customer = customer
        self._order_date = order_date or date.today()
        self._number = number.strip()
        self._tax_table = tax_table
        self._purchase_order = purchase_order.strip()
        self._notes = notes.strip()
        self._shipping_rates = shipping_rates
        self._lines = LineList("order")
        self._products: dict[str, Product] = {}
        self._coupon: Coupon | None = None
        self._status = OrderStatus.DRAFT
        self._history = [StatusChange(OrderStatus.DRAFT, self._order_date)]
        self._cancel_reason = ""
        self._fulfillment: Fulfillment | None = None
        self._invoices: list[Invoice] = []

    @property
    def customer(self) -> Customer:
        return self._customer

    @property
    def order_date(self) -> date:
        return self._order_date

    @property
    def number(self) -> str:
        return self._number

    @property
    def tax_table(self) -> TaxTable:
        return self._tax_table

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
        self._lines.add(line_item)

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
        line = self._lines.add_product(product, quantity, price_list, self._order_date)
        self._products[product.sku] = product
        return line

    def fix_quantities(self) -> dict[str, tuple[int, int]]:
        """Raise the quantities of lines to what the order rules of their products allow, and say what changed.

        A SKU whose total quantity breaks a rule gets its first line raised
        to the nearest allowed total. Returns the old and the new total
        quantity of each SKU that changed. Raise OrderError unless the order is a draft.
        """
        self._require_draft()
        changed = {}
        for sku, product in self._products.items():
            old = self.quantity_of(sku)
            new = nearest_allowed_quantity(product.min_order_quantity, product.order_multiple, old)
            if new != old:
                first = self._lines.find(sku)[0]
                self._lines.replace(first, first.with_quantity(first.quantity + new - old))
                changed[sku] = (old, new)
        return changed

    def update_quantity(self, sku: str, quantity: int) -> LineItem:
        """Change the quantity of the one line with this SKU and return the new line.

        Raise OrderError unless the order is a draft, and InvoicingError if
        the order has no line or more than one line with the SKU.
        """
        self._require_draft()
        found = self._lines.find(normalize_sku(sku))
        if len(found) != 1:
            raise OrderError(f"order has {len(found)} lines with SKU {normalize_sku(sku)}, expected one")
        replacement = found[0].with_quantity(quantity)
        self._lines.replace(found[0], replacement)
        return replacement

    def remove_sku(self, sku: str) -> int:
        """Remove every line of a SKU and return how many lines went. Raise OrderError unless the order is a draft."""
        self._require_draft()
        key = normalize_sku(sku)
        self._products.pop(key, None)
        return self._lines.remove_sku(key)

    def skus(self) -> tuple[str, ...]:
        """The SKUs on the order, each once, in the order they first appear."""
        return self._lines.skus()

    def merge_duplicate_lines(self) -> None:
        """Join lines that differ only in quantity. Raise OrderError unless the order is a draft."""
        self._require_draft()
        self._lines.merge_duplicates()

    @property
    def known_products(self) -> Mapping[str, Product]:
        """The catalog products added with add_product, by SKU. Their quantity rules are checked on confirm."""
        return dict(self._products)

    def quantities(self) -> dict[str, int]:
        """Return the ordered units per SKU, in the order the SKUs first appear."""
        return quantities_by_sku(self.line_items)

    def shipment_problem(self, sku: str, quantity: int) -> str | None:
        """Return why a shipment would be refused, or None when ship would accept it. Nothing ships."""
        return shipment_problem(self, sku, quantity)

    def quantity_of(self, sku: str) -> int:
        """Return how many units of a SKU the order holds, over all its lines."""
        return self._lines.quantity_of(normalize_sku(sku))

    @property
    def largest_line(self) -> LineItem | None:
        """The line with the highest total, the first one on a tie, or None for an order without lines."""
        return self._lines.largest()

    @property
    def total_weight_grams(self) -> int:
        """Weight of all ordered units. Lines without a known weight count as zero."""
        return self._lines.total_weight_grams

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
        self._lines.remove(line_item)

    @property
    def line_items(self) -> tuple[LineItem, ...]:
        return self._lines.items

    def apply_coupon(self, coupon: Coupon) -> None:
        """Attach a coupon. Raise CouponError if it is expired or a coupon is already applied."""
        self._require_draft()
        self._coupon = attach_coupon(self._coupon, coupon, self._order_date, self._customer)

    def remove_coupon(self) -> None:
        self._require_draft()
        self._coupon = None

    @property
    def coupon(self) -> Coupon | None:
        return self._coupon

    @property
    def totals(self) -> InvoiceTotals:
        return calculate_totals(self.line_items, self._customer, self._coupon, self._tax_table, self._order_date)

    @property
    def total(self) -> Decimal:
        """Amount the customer pays for the whole order, after discounts and tax."""
        return self.totals.total

    def credit_check(self, outstanding: Decimal = ZERO) -> CreditCheck:
        """Return how this order uses the credit of its customer.

        outstanding is what the customer already owes on other orders and invoices.
        """
        return credit_check(self._customer, self.total, outstanding)

    def confirm(self, *, outstanding: Decimal = ZERO, on: date | None = None) -> None:
        """Check the order and freeze it.

        outstanding is what the customer already owes. It counts against the credit limit.
        Raise OrderError if the order is invalid or not a draft, and
        CreditLimitError if the total and outstanding are above the credit limit of the customer.
        """
        require_change(self._status, OrderStatus.CONFIRMED)
        validate_order(self, outstanding)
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
        fulfillment = self._require_fulfillment()
        shipment = fulfillment.ship(sku, quantity, on, tracking)
        self._update_status_after_shipping(on)
        return shipment

    def ship_available(self, stock: Mapping[str, int], on: date) -> tuple[Shipment, ...]:
        """Ship what the stock allows of every SKU on backorder, and return the shipments.

        stock maps a SKU to the units in the warehouse. Goods without stock stay on backorder.
        """
        fulfillment = self._require_fulfillment()
        normalized = {normalize_sku(sku): quantity for sku, quantity in stock.items()}
        shipments = fulfillment.ship_available(normalized, on)
        if shipments:
            self._update_status_after_shipping(on)
        return shipments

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
        fulfillment = self._require_fulfillment()
        closed = fulfillment.close_backorder()
        self._update_status_after_shipping(fulfillment.last_shipped_on)
        return closed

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
        return conversion.invoice_shipped(self, self._require_fulfillment(), on)

    def billing_progress(self) -> conversion.BillingProgress:
        """Return how much of the order is invoiced, shipped but not invoiced, waiting to ship, and cancelled.

        The values are line prices before discounts and tax. A draft order has
        shipped nothing, so everything is on backorder.
        """
        if self._fulfillment is None:
            ordered = sum((line.total for line in self.line_items), Decimal("0.00"))
            return conversion.BillingProgress(ordered, ZERO, ordered, ZERO, ZERO)
        return conversion.billing_progress(self, self._fulfillment)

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

    def uninvoiced_shipments(self) -> tuple[conversion.ShipmentBilling, ...]:
        """List the shipped goods that no invoice has billed, shipment by shipment. Nothing is changed.

        Staff use it to decide which shipments to bill. Empty for a draft order.
        """
        if self._fulfillment is None:
            return ()
        return conversion.uninvoiced_by_shipment(self, self._fulfillment)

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
        net = calculate_totals(self._backorder_lines(), self._customer, None, self._tax_table, self._order_date).net
        return shipping_quote(self.backorder, weights, net, self._customer.address.country, used)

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
            self._customer,
            issue_date=on,
            number=f"PRO-{self._number}" if self._number else "PRO",
            tax_table=self._tax_table,
            purchase_order=self._purchase_order,
        )
        for line in self.line_items:
            invoice.add(line)
        if self._coupon is not None:
            invoice.apply_coupon(self._coupon)
        return invoice

    def to_dict(self) -> dict[str, object]:
        """Return the order as a dict of plain values: customer, lines, coupon text, references and status.

        Shipments and invoices are not part of it. from_dict makes a draft from it.
        """
        return {
            "number": self._number,
            "order_date": self._order_date.isoformat(),
            "customer": self._customer.to_dict(),
            "lines": [line.to_dict() for line in self.line_items],
            "coupon": self._coupon.describe() if self._coupon else None,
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
            self._customer,
            order_date=order_date,
            number=number,
            tax_table=self._tax_table,
            purchase_order=self._purchase_order,
            notes=self._notes,
            shipping_rates=self._shipping_rates,
        )
        for line in self.line_items:
            reorder._lines.add(line)
        reorder._products.update(self._products)
        if self._coupon is not None and self._coupon.is_valid_on(order_date):
            reorder.apply_coupon(self._coupon)
        return reorder

    @property
    def invoices(self) -> tuple[Invoice, ...]:
        """The invoices this order has produced, in the order made."""
        return tuple(self._invoices)

    def remember_invoice(self, invoice: Invoice) -> None:
        """Keep an invoice that invoice_shipped made. invoice_shipped calls this."""
        self._invoices.append(invoice)

    @property
    def invoiced_total(self) -> Decimal:
        """The total of all invoices of this order so far."""
        return sum((invoice.total for invoice in self._invoices), Decimal("0.00"))

    def _require_draft(self) -> None:
        if self._status is not OrderStatus.DRAFT:
            raise OrderError(f"an order that is {self._status.value} cannot change")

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
