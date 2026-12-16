"""The invoice: who is billed, for what, and how much."""

from datetime import date
from decimal import Decimal

from invoicing import payment_terms
from invoicing.catalog import Product
from invoicing.customer import Customer
from invoicing.discounts import Coupon
from invoicing.errors import CouponError, InvoicingError
from invoicing.line_item import LineItem
from invoicing.pricing import PriceList
from invoicing.tax import DEFAULT_TAX_TABLE, TaxTable
from invoicing.totals import InvoiceTotals, calculate_totals, tax_rates_for


class Invoice:
    """An invoice for one customer.

    An invoice without a customer gets no tier discount and no tax. A taxable
    customer must live in a jurisdiction the tax table covers. The invoice
    takes at most one coupon. The customer's tier sets the payment terms.

    Totals are calculated in this order: line totals, tier discount, coupon,
    then tax on what is left.
    """

    def __init__(
        self,
        customer: Customer | None = None,
        *,
        issue_date: date | None = None,
        number: str = "",
        tax_table: TaxTable = DEFAULT_TAX_TABLE,
    ) -> None:
        tax_rates_for(customer, tax_table)  # fail now, not when totals are first read
        self._customer = customer
        self._issue_date = issue_date or date.today()
        self._number = number.strip()
        self._tax_table = tax_table
        self._line_items: list[LineItem] = []
        self._coupon: Coupon | None = None

    @property
    def customer(self) -> Customer | None:
        return self._customer

    @property
    def issue_date(self) -> date:
        return self._issue_date

    @property
    def number(self) -> str:
        return self._number

    def add(self, line_item: LineItem) -> None:
        self._line_items.append(line_item)

    def add_product(self, product: Product, quantity: int, price_list: PriceList | None = None) -> LineItem:
        """Add a line for a catalog product and return it.

        The line uses the price from price_list if given, else the list price.
        """
        unit_price = price_list.price_for(product) if price_list else product.unit_price
        line_item = LineItem.from_product(product, quantity, unit_price)
        self.add(line_item)
        return line_item

    def remove(self, line_item: LineItem) -> None:
        """Remove the first line equal to line_item. Raise InvoicingError if there is none."""
        try:
            self._line_items.remove(line_item)
        except ValueError:
            raise InvoicingError(f"invoice has no line {line_item.description!r}") from None

    @property
    def line_items(self) -> tuple[LineItem, ...]:
        return tuple(self._line_items)

    def apply_coupon(self, coupon: Coupon) -> None:
        """Attach a coupon. Raise CouponError if it is expired or a coupon is already applied."""
        if self._coupon is not None:
            raise CouponError(f"coupon {self._coupon.code} is already applied")
        if coupon.is_expired_on(self.issue_date):
            raise CouponError(f"coupon {coupon.code} expired on {coupon.expires_on}")
        self._coupon = coupon

    def remove_coupon(self) -> None:
        self._coupon = None

    @property
    def coupon(self) -> Coupon | None:
        return self._coupon

    @property
    def totals(self) -> InvoiceTotals:
        return calculate_totals(self._line_items, self._customer, self._coupon, self._tax_table)

    @property
    def subtotal(self) -> Decimal:
        return self.totals.subtotal

    @property
    def discount_total(self) -> Decimal:
        return self.totals.discount_total

    @property
    def tax(self) -> Decimal:
        return self.totals.tax

    @property
    def total(self) -> Decimal:
        """Amount the customer pays, after discounts and tax."""
        return self.totals.total

    @property
    def payment_terms_days(self) -> int:
        return payment_terms.payment_terms_days(self.customer)

    @property
    def due_date(self) -> date:
        return payment_terms.due_date(self.issue_date, self.customer)

    def is_overdue_on(self, day: date) -> bool:
        return day > self.due_date

    def late_fee_on(self, day: date) -> Decimal:
        """Late fee owed if the invoice is paid on the given day."""
        return payment_terms.late_fee(self.total, payment_terms.due_date(self.issue_date, None), day)

    def amount_due_on(self, day: date) -> Decimal:
        """Total plus any late fee, if the invoice is paid on the given day."""
        return self.total + self.late_fee_on(day)
