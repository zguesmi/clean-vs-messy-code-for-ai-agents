"""The invoice: who is billed, for what, and how much."""

import json
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from enum import Enum
from typing import TYPE_CHECKING

from invoicing.catalog.price_list import PriceList
from invoicing.catalog.product import Product
from invoicing.core.dates import add_months
from invoicing.core.errors import InvoiceError
from invoicing.core.money import ZERO, percent_of, round_to_step, split_amount
from invoicing.customers.customer import Customer
from invoicing.discounts.coupons import Coupon, attach_coupon
from invoicing.documents.line_item import LineItem
from invoicing.documents.lines import LineList, subtotals_by_category
from invoicing.documents.totals import InvoiceTotals, calculate_totals
from invoicing.invoices import late_fees, payment_terms
from invoicing.invoices.late_fees import LateFeePolicy
from invoicing.invoices.payment_terms import PaymentTerms
from invoicing.tax.category import TaxCategory
from invoicing.tax.jurisdictions import DEFAULT_TAX_TABLE
from invoicing.tax.table import TaxTable
from invoicing.tax.taxable import tax_rates_for

if TYPE_CHECKING:
    from invoicing.credit_notes.credit_note import CreditNote


class InvoiceStatus(Enum):
    """Where an invoice is in its life.

    A new invoice is a DRAFT and can change. finalize() makes it ISSUED, and
    from then on it cannot change. void() cancels an ISSUED invoice.
    """

    DRAFT = "draft"
    ISSUED = "issued"
    VOID = "void"


@dataclass(frozen=True)
class Installment:
    """One payment of an installment plan."""

    number: int
    due_date: date
    amount: Decimal


class Invoice:
    """An invoice for one customer.

    An invoice without a customer gets no tier discount and no tax. A taxable
    customer must live in a jurisdiction the tax table covers. The invoice
    takes at most one coupon. The customer's tier sets the payment terms.

    Totals are calculated in this order: line totals, tier discount, coupon,
    then tax on what is left.

    terms are payment terms agreed for this invoice. They replace the terms
    of the customer's tier. purchase_order is the customer's order reference
    and notes is free text for the customer. Both are printed on the invoice.
    """

    def __init__(
        self,
        customer: Customer | None = None,
        *,
        issue_date: date | None = None,
        number: str = "",
        tax_table: TaxTable = DEFAULT_TAX_TABLE,
        terms: PaymentTerms | None = None,
        purchase_order: str = "",
        notes: str = "",
    ) -> None:
        tax_rates_for(customer, tax_table)  # fail now, not when totals are first read
        self._customer = customer
        self._issue_date = issue_date or date.today()
        self._number = number.strip()
        self._tax_table = tax_table
        self._terms = terms
        self._purchase_order = purchase_order.strip()
        self._notes = notes.strip()
        self._status = InvoiceStatus.DRAFT
        self._void_reason = ""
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

    @property
    def terms(self) -> PaymentTerms | None:
        return self._terms

    @property
    def purchase_order(self) -> str:
        return self._purchase_order

    @property
    def notes(self) -> str:
        return self._notes

    @property
    def status(self) -> InvoiceStatus:
        return self._status

    @property
    def void_reason(self) -> str:
        """Why the invoice was voided. Empty unless the invoice is void."""
        return self._void_reason

    def finalize(self) -> None:
        """Issue the invoice. It cannot change afterwards.

        Raise InvoiceError if the invoice is not a draft, has no number or has no lines.
        """
        self._require_draft()
        if not self._number:
            raise InvoiceError("an invoice needs a number before it is issued")
        if not len(self._lines):
            raise InvoiceError("an invoice needs at least one line before it is issued")
        self._status = InvoiceStatus.ISSUED

    def void(self, reason: str) -> None:
        """Cancel an issued invoice.

        Raise InvoiceError if the invoice is not issued, a credit note exists
        for it, or no reason is given.
        """
        if self._status is not InvoiceStatus.ISSUED:
            raise InvoiceError(f"an invoice that is {self._status.value} cannot be voided")
        if self._credit_notes:
            raise InvoiceError("an invoice with credit notes cannot be voided")
        if not reason.strip():
            raise InvoiceError("voiding an invoice needs a reason")
        self._status = InvoiceStatus.VOID
        self._void_reason = reason.strip()

    def add(self, line_item: LineItem) -> None:
        self._require_draft()
        self._lines.add(line_item)

    def add_product(self, product: Product, quantity: int, price_list: PriceList | None = None) -> LineItem:
        """Add a line for a catalog product and return it.

        The line uses the price from price_list if given, else the list price.
        """
        self._require_draft()
        return self._lines.add_product(product, quantity, price_list, self._issue_date)

    def remove(self, line_item: LineItem) -> None:
        """Remove the first line equal to line_item. Raise InvoicingError if there is none."""
        self._require_draft()
        self._lines.remove(line_item)

    def merge_duplicate_lines(self) -> None:
        """Join lines that differ only in quantity into one line with the summed quantity."""
        self._require_draft()
        self._lines.merge_duplicates()

    def subtotals_by_category(self) -> dict[TaxCategory, Decimal]:
        """Return the line total of each tax category that has lines, in TaxCategory order, before discounts."""
        return subtotals_by_category(self.line_items)

    @property
    def largest_line(self) -> LineItem | None:
        """The line with the highest total, the first one on a tie, or None for an invoice without lines."""
        return self._lines.largest()

    @property
    def total_weight_grams(self) -> int:
        """Weight of all units on the invoice. Lines without a known weight count as zero."""
        return self._lines.total_weight_grams

    @property
    def line_items(self) -> tuple[LineItem, ...]:
        return self._lines.items

    def apply_coupon(self, coupon: Coupon) -> None:
        """Attach a coupon. Raise CouponError if it is expired or a coupon is already applied."""
        self._require_draft()
        self._coupon = attach_coupon(self._coupon, coupon, self.issue_date, self._customer)

    def remove_coupon(self) -> None:
        self._require_draft()
        self._coupon = None

    @property
    def coupon(self) -> Coupon | None:
        return self._coupon

    @property
    def totals(self) -> InvoiceTotals:
        return calculate_totals(self.line_items, self._customer, self._coupon, self._tax_table, self._issue_date)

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
        if self._terms is not None:
            return (self.due_date - self.issue_date).days
        return payment_terms.payment_terms_days(self.customer)

    @property
    def due_date(self) -> date:
        return payment_terms.due_date(self.issue_date, self.customer, self._terms)

    def is_overdue_on(self, day: date) -> bool:
        return day > self.due_date

    def late_fee_on(self, day: date, policy: LateFeePolicy = late_fees.DEFAULT_LATE_FEE_POLICY) -> Decimal:
        """Late fee owed if the invoice is paid on the given day. The policy sets how fees grow."""
        return late_fees.late_fee(self.total, payment_terms.due_date(self.issue_date, None), day, policy)

    def days_until_late_fee_cap(self, policy: LateFeePolicy) -> int | None:
        """Return the days after the due date at which the late fee of a policy stops growing, or None without a cap."""
        return late_fees.days_until_cap(self.total, policy)

    def early_payment_discount_on(self, day: date) -> Decimal:
        """Discount for paying on the given day. Zero unless the terms give an early payment discount.

        The discount applies up to and including the last day of the discount period.
        """
        deadline = self._terms.discount_deadline(self.issue_date) if self._terms else None
        if deadline is None or day > deadline:
            return ZERO
        return percent_of(self.total, self._terms.discount_percent)

    def amount_due_on(self, day: date) -> Decimal:
        """Total plus any late fee, less any early payment discount, if the invoice is paid on the given day."""
        return self.total + self.late_fee_on(day) - self.early_payment_discount_on(day)

    def to_dict(self) -> dict[str, object]:
        """Return the invoice as a dict of plain values, for storage or for another system.

        The dict holds the customer, the lines, the coupon as text, the
        payment terms as text, the references and the status. The tax table
        is not part of it: from_dict takes one.
        """
        return {
            "number": self._number,
            "issue_date": self._issue_date.isoformat(),
            "customer": self._customer.to_dict() if self._customer else None,
            "lines": [line.to_dict() for line in self.line_items],
            "coupon": self._coupon.describe() if self._coupon else None,
            "terms": self._terms.describe() if self._terms else None,
            "purchase_order": self._purchase_order,
            "notes": self._notes,
            "status": self._status.value,
            "void_reason": self._void_reason,
        }

    @classmethod
    def from_dict(cls, data: dict[str, object], tax_table: TaxTable = DEFAULT_TAX_TABLE) -> "Invoice":
        """Make an invoice from the dict that to_dict gives.

        The invoice gets the status it had. A coupon comes back as it is
        written by Coupon.describe, so a coupon with a restriction that the
        text cannot show, such as tiers, loses it.

        Raises:
            ValueError: If the dict is missing the issue date or a value is not valid.
        """
        if "issue_date" not in data:
            raise ValueError("invoice is missing issue_date")
        customer = data.get("customer")
        invoice = cls(
            Customer.from_dict(customer) if customer else None,
            issue_date=date.fromisoformat(str(data["issue_date"])),
            number=str(data.get("number", "")),
            tax_table=tax_table,
            terms=PaymentTerms.parse(str(data["terms"])) if data.get("terms") else None,
            purchase_order=str(data.get("purchase_order", "")),
            notes=str(data.get("notes", "")),
        )
        for line in data.get("lines", []):
            invoice.add(LineItem.from_dict(line))
        if data.get("coupon"):
            invoice._coupon = Coupon.parse(str(data["coupon"]))
        status = InvoiceStatus(str(data.get("status", InvoiceStatus.DRAFT.value)))
        if status is not InvoiceStatus.DRAFT:
            invoice.finalize()
        if status is InvoiceStatus.VOID:
            invoice.void(str(data.get("void_reason", "")) or "Voided")
        return invoice

    def to_json(self) -> str:
        """Return the invoice as JSON text with the keys of to_dict, sorted, indented by two spaces."""
        return json.dumps(self.to_dict(), indent=2, sort_keys=True)

    @classmethod
    def from_json(cls, text: str, tax_table: TaxTable = DEFAULT_TAX_TABLE) -> "Invoice":
        """Make an invoice from JSON text that to_json gives. Raise ValueError if the text is not valid JSON."""
        try:
            data = json.loads(text)
        except json.JSONDecodeError as error:
            raise ValueError(f"not valid JSON: {error}") from None
        if not isinstance(data, dict):
            raise ValueError("an invoice in JSON is an object")
        return cls.from_dict(data, tax_table)

    def status_on(self, day: date) -> str:
        """Return where the invoice stands on a day, by its due date: "not due", "due today" or "overdue".

        It looks at the due date only. The ledger knows whether money came in.
        """
        if day < self.due_date:
            return "not due"
        return "due today" if day == self.due_date else "overdue"

    def late_interest_on(self, day: date, annual_rate: Decimal) -> Decimal:
        """Interest owed if the invoice is paid on a day, at a yearly rate as a fraction."""
        return late_fees.late_interest(self.total, self.due_date, day, annual_rate)

    def copy_for(self, customer: Customer | None, issue_date: date, number: str = "") -> "Invoice":
        """Return a draft with the lines, coupon, terms and notes of this invoice, for another customer or day.

        Use it for invoices that repeat. The coupon is kept only if it is valid on the new day.
        """
        copy = Invoice(
            customer,
            issue_date=issue_date,
            number=number,
            tax_table=self._tax_table,
            terms=self._terms,
            purchase_order=self._purchase_order,
            notes=self._notes,
        )
        for line in self.line_items:
            copy.add(line)
        if self._coupon is not None and self._coupon.is_valid_on(issue_date):
            copy.apply_coupon(self._coupon)
        return copy

    def cash_total(self, step: Decimal = Decimal("0.05")) -> Decimal:
        """Return the total rounded to the smallest coin, for a payment in cash. The step is 0.05 by default."""
        return round_to_step(self.total, step)

    def cash_rounding(self, step: Decimal = Decimal("0.05")) -> Decimal:
        """Return what rounding to the smallest coin adds to the total. It is negative when the total is rounded down."""
        return self.cash_total(step) - self.total

    def installments(self, count: int, first_due: date | None = None) -> tuple[Installment, ...]:
        """Split the total into equal monthly payments.

        The first payment is due on first_due, which defaults to the due date
        of the invoice. Every later one follows a month after the one before.
        Leftover cents go to the first payments, so the payments add up to the total.

        Raise ValueError if count is below one.
        """
        start = first_due or self.due_date
        amounts = split_amount(self.total, count)
        return tuple(Installment(number, add_months(start, number - 1), amount) for number, amount in enumerate(amounts, start=1))

    @property
    def credit_notes(self) -> tuple["CreditNote", ...]:
        """The credit notes issued against this invoice, in the order issued."""
        return tuple(self._credit_notes)

    def record_credit_note(self, credit_note: "CreditNote") -> None:
        """Remember a credit note issued against this invoice.

        credit_invoice calls this. Crediting then knows what is already credited.
        """
        if self._status is InvoiceStatus.VOID:
            raise InvoiceError("a void invoice cannot be credited")
        self._credit_notes.append(credit_note)

    def _require_draft(self) -> None:
        if self._status is not InvoiceStatus.DRAFT:
            raise InvoiceError(f"an invoice that is {self._status.value} cannot change")


class RecurringInvoice:
    """A template that makes the same invoice again and again on a schedule.

    The template is an invoice with the lines, terms and notes to repeat. The
    schedule has a first issue day, a number of months between invoices and
    an optional last day. issue_due_invoices makes every invoice that is due
    and not made yet, so a job that runs late catches up. Each invoice gets
    the number prefix plus the count of invoices made so far.
    """

    def __init__(
        self,
        template: Invoice,
        first_issue: date,
        *,
        every_months: int = 1,
        until: date | None = None,
        number_prefix: str = "REC-",
    ) -> None:
        if every_months < 1:
            raise InvoiceError("every_months must be at least 1")
        if until is not None and until < first_issue:
            raise InvoiceError("a schedule cannot end before it starts")
        self._template = template
        self._first_issue = first_issue
        self._every_months = every_months
        self._until = until
        self._number_prefix = number_prefix
        self._issued = 0

    @property
    def issued(self) -> int:
        """How many invoices the schedule has made."""
        return self._issued

    def issue_day(self, index: int) -> date:
        """Return the day the invoice with this index, counted from zero, is issued. Days are counted from the first issue day."""
        return add_months(self._first_issue, index * self._every_months)

    def next_issue_day(self) -> date | None:
        """Return the day the next invoice is issued, or None when the schedule is over."""
        day = self.issue_day(self._issued)
        return None if self._until is not None and day > self._until else day

    def issue_due_invoices(self, today: date) -> tuple[Invoice, ...]:
        """Make every invoice that is due on or before today and has not been made, oldest first.

        Each invoice is a draft that is dated with its own issue day. A
        template coupon that is no longer valid on that day is left off.
        """
        invoices = []
        while True:
            day = self.next_issue_day()
            if day is None or day > today:
                return tuple(invoices)
            self._issued += 1
            invoices.append(self._template.copy_for(self._template.customer, day, f"{self._number_prefix}{self._issued:04d}"))
