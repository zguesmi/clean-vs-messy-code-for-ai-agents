"""The credit note: money given back to a customer."""

from collections.abc import Iterable
from datetime import date
from decimal import Decimal
from enum import Enum

from invoicing.core.errors import CreditNoteError
from invoicing.customers.customer import Customer
from invoicing.discounts.coupons import Coupon
from invoicing.documents.line_item import LineItem
from invoicing.documents.totals import InvoiceTotals, calculate_totals
from invoicing.tax.jurisdictions import DEFAULT_TAX_TABLE
from invoicing.tax.table import TaxTable
from invoicing.tax.taxable import tax_rates_for


class CreditReason(Enum):
    """Why an invoice is credited. Reports group credit notes by it."""

    RETURN = "return"
    DAMAGED = "damaged"
    PRICE_ADJUSTMENT = "price adjustment"
    BILLING_ERROR = "billing error"
    GOODWILL = "goodwill"
    CANCELLATION = "cancellation"
    OTHER = "other"


class CreditNote:
    """A credit note for one customer. It cannot change after it is made.

    A credit note lists the lines it credits. Its totals use the same
    calculation as an invoice: tier discount, coupon, then tax. The lines
    carry positive amounts, and the total is the amount the customer gets
    back.

    invoice_number is the number of the invoice the note corrects. It is
    empty for notes that no invoice backs, such as the credit for the unused
    days of a subscription.
    """

    def __init__(
        self,
        customer: Customer | None,
        number: str,
        line_items: Iterable[LineItem],
        *,
        invoice_number: str = "",
        issue_date: date | None = None,
        reason: str = "",
        coupon: Coupon | None = None,
        tax_table: TaxTable = DEFAULT_TAX_TABLE,
        reason_code: CreditReason = CreditReason.OTHER,
    ) -> None:
        lines = tuple(line_items)
        if not lines:
            raise CreditNoteError("a credit note needs at least one line")
        tax_rates_for(customer, tax_table)  # fail now, not when totals are first read
        self._customer = customer
        self._number = number.strip()
        self._line_items = lines
        self._invoice_number = invoice_number.strip()
        self._issue_date = issue_date or date.today()
        self._reason = reason.strip()
        self._coupon = coupon
        self._tax_table = tax_table
        self._reason_code = reason_code

    @property
    def number(self) -> str:
        return self._number

    @property
    def invoice_number(self) -> str:
        return self._invoice_number

    @property
    def customer(self) -> Customer | None:
        return self._customer

    @property
    def issue_date(self) -> date:
        return self._issue_date

    @property
    def reason(self) -> str:
        return self._reason

    @property
    def reason_code(self) -> CreditReason:
        return self._reason_code

    def credited_quantity(self, sku: str) -> int:
        """Return how many units of a SKU the note credits. The SKU must be normalized."""
        return sum(item.quantity for item in self._line_items if item.sku == sku)

    @property
    def is_empty_value(self) -> bool:
        """True when the note credits nothing: all its lines are free."""
        return not self.totals.subtotal

    def describe(self) -> str:
        """Return the note in one line: number, reason and the amount the customer gets back."""
        label = self._number or "(no number)"
        return f"Credit note {label}, {self._reason_code.value}, {self.total}"

    @property
    def line_items(self) -> tuple[LineItem, ...]:
        return self._line_items

    @property
    def coupon(self) -> Coupon | None:
        return self._coupon

    @property
    def tax_table(self) -> TaxTable:
        return self._tax_table

    @property
    def totals(self) -> InvoiceTotals:
        return calculate_totals(self._line_items, self._customer, self._coupon, self._tax_table, self._issue_date)

    @property
    def total(self) -> Decimal:
        """Amount the customer gets back, after discounts and tax."""
        return self.totals.total
