"""The invoice: who is billed, for what, and how much."""

from datetime import date
from decimal import Decimal
from typing import TYPE_CHECKING

from invoicing.catalog.price_list import PriceList
from invoicing.catalog.product import Product
from invoicing.core.errors import CouponError
from invoicing.customers.customer import Customer
from invoicing.discounts.coupons import Coupon
from invoicing.documents.line_item import LineItem
from invoicing.documents.lines import LineList
from invoicing.documents.totals import InvoiceTotals, calculate_totals
from invoicing.invoices import late_fees, payment_terms
from invoicing.tax.jurisdictions import DEFAULT_TAX_TABLE
from invoicing.tax.table import TaxTable
from invoicing.tax.taxable import tax_rates_for

if TYPE_CHECKING:
    from invoicing.credit_notes.credit_note import CreditNote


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
        self._lines = LineList("invoice")
        self._coupon: Coupon | None = None
        self._credit_notes: list["CreditNote"] = []

    @property
    def customer(self) -> Customer | None:
        return self._customer

    @property
    def issue_date(self) -> date:
        return self._issue_date

    @property
    def number(self) -> str:
        return self._number

    @property
    def tax_table(self) -> TaxTable:
        return self._tax_table

    def add(self, line_item: LineItem) -> None:
        self._lines.add(line_item)

    def add_product(self, product: Product, quantity: int, price_list: PriceList | None = None) -> LineItem:
        """Add a line for a catalog product and return it.

        The line uses the price from price_list if given, else the list price.
        """
        return self._lines.add_product(product, quantity, price_list)

    def remove(self, line_item: LineItem) -> None:
        """Remove the first line equal to line_item. Raise InvoicingError if there is none."""
        self._lines.remove(line_item)

    @property
    def line_items(self) -> tuple[LineItem, ...]:
        return self._lines.items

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
        return calculate_totals(self.line_items, self._customer, self._coupon, self._tax_table)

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
        return late_fees.late_fee(self.total, payment_terms.due_date(self.issue_date, None), day)

    def amount_due_on(self, day: date) -> Decimal:
        """Total plus any late fee, if the invoice is paid on the given day."""
        return self.total + self.late_fee_on(day)

    @property
    def credit_notes(self) -> tuple["CreditNote", ...]:
        """The credit notes issued against this invoice, in the order issued."""
        return tuple(self._credit_notes)

    def record_credit_note(self, credit_note: "CreditNote") -> None:
        """Remember a credit note issued against this invoice.

        credit_invoice calls this. Crediting then knows what is already credited.
        """
        self._credit_notes.append(credit_note)
