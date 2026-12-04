"""The credit note: money given back to a customer."""

import json
from collections.abc import Iterable
from dataclasses import dataclass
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


@dataclass(frozen=True)
class CreditNoteSummary:
    """The amounts of a credit note in one record."""

    number: str
    lines: int
    units: int
    subtotal: Decimal
    discounts: Decimal
    tax: Decimal
    total: Decimal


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

    @property
    def unit_count(self) -> int:
        """How many units the note credits, over all its lines."""
        return sum(item.quantity for item in self._line_items)

    def summary(self) -> "CreditNoteSummary":
        """Return the amounts of the note in one record: lines, units, subtotal, discounts, tax and total."""
        totals = self.totals
        return CreditNoteSummary(
            self._number, len(self._line_items), self.unit_count, totals.subtotal, totals.discount_total, totals.tax, totals.total
        )

    def share_of(self, invoice_total: Decimal) -> Decimal | None:
        """Return the total of the note as a fraction of an invoice total, to four decimals. None for an invoice of zero."""
        if invoice_total <= 0:
            return None
        return (self.total / invoice_total).quantize(Decimal("0.0001"))

    def with_number(self, number: str) -> "CreditNote":
        """Return a copy of the note with another number. Use it when numbers are given out after the note is made."""
        return CreditNote(
            self._customer,
            number,
            self._line_items,
            invoice_number=self._invoice_number,
            issue_date=self._issue_date,
            reason=self._reason,
            coupon=self._coupon,
            tax_table=self._tax_table,
            reason_code=self._reason_code,
        )

    def to_json(self) -> str:
        """Return the note as JSON text with the keys of to_dict, sorted, indented by two spaces."""
        return json.dumps(self.to_dict(), indent=2, sort_keys=True)

    @classmethod
    def from_json(cls, text: str, tax_table: TaxTable = DEFAULT_TAX_TABLE) -> "CreditNote":
        """Make a credit note from JSON text that to_json gives. Raise ValueError if the text is not a JSON object."""
        try:
            data = json.loads(text)
        except json.JSONDecodeError as error:
            raise ValueError(f"not valid JSON: {error}") from None
        if not isinstance(data, dict):
            raise ValueError("a credit note in JSON is an object")
        return cls.from_dict(data, tax_table)

    @property
    def tax_credited(self) -> Decimal:
        """The tax the customer gets back with the credit note."""
        return self.totals.tax

    @property
    def net_credited(self) -> Decimal:
        """What the customer gets back without tax: the subtotal less discounts."""
        return self.totals.net

    def covers_invoice(self, invoice_total: Decimal) -> bool:
        """Return True if the credit note gives back the whole total of an invoice."""
        return self.total >= invoice_total

    def to_dict(self) -> dict[str, object]:
        """Return the credit note as a dict of plain values. from_dict reads it back."""
        return {
            "number": self._number,
            "issue_date": self._issue_date.isoformat(),
            "customer": self._customer.to_dict() if self._customer else None,
            "lines": [line.to_dict() for line in self._line_items],
            "invoice_number": self._invoice_number,
            "reason": self._reason,
            "reason_code": self._reason_code.value,
            "coupon": self._coupon.describe() if self._coupon else None,
        }

    @classmethod
    def from_dict(cls, data: dict[str, object], tax_table: TaxTable = DEFAULT_TAX_TABLE) -> "CreditNote":
        """Make a credit note from the dict that to_dict gives.

        Raises:
            ValueError: If lines or issue_date is missing, or a value is not valid.
            CreditNoteError: If the credit note has no lines.
        """
        if "issue_date" not in data or "lines" not in data:
            raise ValueError("credit note is missing issue_date or lines")
        customer = data.get("customer")
        return cls(
            Customer.from_dict(customer) if customer else None,
            str(data.get("number", "")),
            [LineItem.from_dict(line) for line in data["lines"]],
            invoice_number=str(data.get("invoice_number", "")),
            issue_date=date.fromisoformat(str(data["issue_date"])),
            reason=str(data.get("reason", "")),
            coupon=Coupon.parse(str(data["coupon"])) if data.get("coupon") else None,
            tax_table=tax_table,
            reason_code=CreditReason(str(data.get("reason_code", CreditReason.OTHER.value))),
        )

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
