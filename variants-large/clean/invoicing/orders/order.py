"""The order: what a customer wants to buy, and how it is shipped."""

from datetime import date
from decimal import Decimal

from invoicing.catalog.price_list import PriceList
from invoicing.catalog.product import Product
from invoicing.catalog.sku import normalize_sku
from invoicing.core.errors import OrderError
from invoicing.core.money import ZERO
from invoicing.customers.credit_limit import CreditCheck, credit_check
from invoicing.customers.customer import Customer
from invoicing.discounts.coupons import Coupon, attach_coupon
from invoicing.documents.line_item import LineItem
from invoicing.documents.lines import LineList
from invoicing.documents.totals import InvoiceTotals, calculate_totals
from invoicing.invoices.invoice import Invoice
from invoicing.orders import conversion
from invoicing.orders.fulfillment import Fulfillment, Shipment
from invoicing.orders.status import OrderStatus, require_change
from invoicing.orders.validation import validate_order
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
    """

    def __init__(
        self,
        customer: Customer,
        *,
        order_date: date | None = None,
        number: str = "",
        tax_table: TaxTable = DEFAULT_TAX_TABLE,
    ) -> None:
        tax_rates_for(customer, tax_table)  # fail now, not when totals are first read
        self._customer = customer
        self._order_date = order_date or date.today()
        self._number = number.strip()
        self._tax_table = tax_table
        self._lines = LineList("order")
        self._coupon: Coupon | None = None
        self._status = OrderStatus.DRAFT
        self._fulfillment: Fulfillment | None = None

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
    def status(self) -> OrderStatus:
        return self._status

    def add(self, line_item: LineItem) -> None:
        """Add a line. Raise OrderError unless the order is a draft."""
        self._require_draft()
        self._lines.add(line_item)

    def add_product(self, product: Product, quantity: int, price_list: PriceList | None = None) -> LineItem:
        """Add a line for a catalog product and return it. Raise OrderError unless the order is a draft."""
        self._require_draft()
        return self._lines.add_product(product, quantity, price_list)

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

    def confirm(self, *, outstanding: Decimal = ZERO) -> None:
        """Check the order and freeze it.

        outstanding is what the customer already owes. It counts against the credit limit.
        Raise OrderError if the order is invalid or not a draft, and
        CreditLimitError if the total and outstanding are above the credit limit of the customer.
        """
        require_change(self._status, OrderStatus.CONFIRMED)
        validate_order(self, outstanding)
        self._fulfillment = Fulfillment({sku: self._lines.quantity_of(sku) for sku in self._ordered_skus()})
        self._status = OrderStatus.CONFIRMED

    def cancel(self) -> None:
        """Cancel a draft or confirmed order. Raise OrderError once goods have shipped."""
        require_change(self._status, OrderStatus.CANCELLED)
        self._status = OrderStatus.CANCELLED

    def ship(self, sku: str, quantity: int, on: date) -> Shipment:
        """Ship goods of a confirmed order and return the shipment.

        The order becomes SHIPPED when the last unit ships and PARTLY_SHIPPED before.

        Raises:
            OrderError: If the order is not confirmed, the SKU is not in the
                order, or the quantity is more than what is on backorder.
        """
        fulfillment = self._require_fulfillment()
        shipment = fulfillment.ship(sku, quantity, on)
        self._status = OrderStatus.SHIPPED if fulfillment.is_complete else OrderStatus.PARTLY_SHIPPED
        return shipment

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

    def _ordered_skus(self) -> list[str]:
        return list(dict.fromkeys(line.sku for line in self.line_items))

    def _require_draft(self) -> None:
        if self._status is not OrderStatus.DRAFT:
            raise OrderError(f"an order that is {self._status.value} cannot change")

    def _require_fulfillment(self) -> Fulfillment:
        if self._fulfillment is None or self._status is OrderStatus.CANCELLED:
            raise OrderError(f"an order that is {self._status.value} cannot ship")
        return self._fulfillment
