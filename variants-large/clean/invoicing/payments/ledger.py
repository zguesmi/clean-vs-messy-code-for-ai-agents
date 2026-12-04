"""The ledger: invoices, credit notes and payments of all customers."""

from dataclasses import dataclass
from datetime import date
from decimal import Decimal

from invoicing.core.dates import ReportPeriod
from invoicing.core.errors import PaymentError
from invoicing.core.money import sum_amounts
from invoicing.core.numbering import next_number_after
from invoicing.credit_notes.credit_note import CreditNote
from invoicing.invoices.invoice import Invoice, InvoiceStatus
from invoicing.payments.allocation import Allocation, allocate_payment
from invoicing.payments.balances import is_open, open_amount
from invoicing.payments.payment import Payment


@dataclass(frozen=True)
class _Applied:
    """Money of a payment or credit note that was set against one invoice on one day."""

    invoice_number: str
    amount: Decimal
    on: date


class Ledger:
    """Everything that was invoiced, credited and paid.

    Record documents in the order they happen. A credit note that names an
    invoice is set against it at once. A payment is spread over the open
    invoices of its customer, oldest first. Money that finds no open invoice
    stays as unapplied credit of the customer.
    """

    def __init__(self) -> None:
        self._invoices: dict[str, Invoice] = {}
        self._credit_notes: dict[str, CreditNote] = {}
        self._payments: list[Payment] = []
        self._applied: list[_Applied] = []

    def record_invoice(self, invoice: Invoice) -> None:
        """Record an invoice. It needs a customer and a number that the ledger has not seen."""
        if invoice.customer is None:
            raise PaymentError("an invoice needs a customer to enter the ledger")
        if not invoice.number:
            raise PaymentError("an invoice needs a number to enter the ledger")
        if invoice.status is InvoiceStatus.VOID:
            raise PaymentError(f"invoice {invoice.number} is void")
        if invoice.number in self._invoices:
            raise PaymentError(f"ledger has invoice {invoice.number} already")
        self._invoices[invoice.number] = invoice

    def record_credit_note(self, credit_note: CreditNote) -> None:
        """Record a credit note and set it against its invoice, up to what the invoice still owes.

        Raise PaymentError if the note has no customer or number, repeats a
        number, or names an invoice that the ledger does not have or that
        belongs to another customer.
        """
        if credit_note.customer is None:
            raise PaymentError("a credit note needs a customer to enter the ledger")
        if not credit_note.number:
            raise PaymentError("a credit note needs a number to enter the ledger")
        if credit_note.number in self._credit_notes:
            raise PaymentError(f"ledger has credit note {credit_note.number} already")
        if credit_note.invoice_number:
            invoice = self.invoice(credit_note.invoice_number)
            if invoice.customer != credit_note.customer:
                raise PaymentError(f"credit note {credit_note.number} belongs to another customer than invoice {invoice.number}")
            self._apply(invoice.number, credit_note.total, credit_note.issue_date)
        self._credit_notes[credit_note.number] = credit_note

    def record_payment(self, payment: Payment) -> tuple[Allocation, ...]:
        """Record a payment and return how it was spread over invoices.

        The payment goes to the invoices of its customer that were issued on
        or before the day it was received, oldest first.
        """
        candidates = [
            (invoice.number, self.open_amount(invoice.number))
            for invoice in self.invoices(payment.customer_id, payment.received_on)
        ]
        allocations = allocate_payment(payment.amount, candidates)
        self._payments.append(payment)
        for allocation in allocations:
            self._applied.append(_Applied(allocation.invoice_number, allocation.amount, payment.received_on))
        return allocations

    def invoice(self, invoice_number: str) -> Invoice:
        """Return the invoice with this number. Raise PaymentError if the ledger has none."""
        try:
            return self._invoices[invoice_number]
        except KeyError:
            raise PaymentError(f"ledger has no invoice {invoice_number}") from None

    def invoices(self, customer_id: str | None = None, on: date | None = None) -> tuple[Invoice, ...]:
        """Return recorded invoices, oldest issue date first.

        Args:
            customer_id: Only the invoices of this customer. None means all customers.
            on: Only the invoices issued on or before this day. None means all.
        """
        found = [
            invoice
            for invoice in self._invoices.values()
            if (customer_id is None or invoice.customer.customer_id == customer_id)
            and (on is None or invoice.issue_date <= on)
        ]
        return tuple(sorted(found, key=lambda invoice: invoice.issue_date))

    def invoices_between(self, period: ReportPeriod) -> tuple[Invoice, ...]:
        """Return the invoices issued in a period, ends included, oldest first."""
        return tuple(invoice for invoice in self.invoices() if period.contains(invoice.issue_date))

    def credit_notes_between(self, period: ReportPeriod) -> tuple[CreditNote, ...]:
        """Return the credit notes issued in a period, ends included, in the order recorded."""
        return tuple(note for note in self._credit_notes.values() if period.contains(note.issue_date))

    def knows_customer(self, customer_id: str) -> bool:
        """Return True if the ledger holds an invoice, credit note or payment of the customer."""
        return (
            customer_id in self.customer_ids()
            or bool(self.credit_notes(customer_id))
            or bool(self.payments(customer_id))
        )

    def credit_notes(self, customer_id: str | None = None) -> tuple[CreditNote, ...]:
        """Return recorded credit notes in the order recorded. None means all customers."""
        return tuple(
            note
            for note in self._credit_notes.values()
            if customer_id is None or note.customer.customer_id == customer_id
        )

    def payments(self, customer_id: str | None = None) -> tuple[Payment, ...]:
        """Return recorded payments in the order recorded. None means all customers."""
        return tuple(payment for payment in self._payments if customer_id is None or payment.customer_id == customer_id)

    def next_invoice_number(self, prefix: str = "INV-") -> str:
        """Return the next free invoice number of a prefix, such as INV-0008 after INV-0007."""
        return next_number_after(prefix, self._invoices)

    def customer_ids(self) -> tuple[str, ...]:
        """Return the IDs of all customers that have an invoice, sorted."""
        return tuple(sorted({invoice.customer.customer_id for invoice in self._invoices.values()}))

    def open_amount(self, invoice_number: str, on: date | None = None) -> Decimal:
        """Return what is still to pay on an invoice.

        Args:
            invoice_number: The invoice to look at.
            on: Count only the payments and credit notes applied on or before this day. None counts all.

        Raises:
            PaymentError: If the ledger has no such invoice.
        """
        invoice = self.invoice(invoice_number)
        applied = sum_amounts(
            item.amount for item in self._applied if item.invoice_number == invoice_number and (on is None or item.on <= on)
        )
        return open_amount(invoice.total, applied)

    def open_invoices(self, customer_id: str | None = None, on: date | None = None) -> tuple[Invoice, ...]:
        """Return the invoices that still have money to pay, oldest first.

        Args:
            customer_id: Only the invoices of this customer. None means all customers.
            on: Look at the books as they stood on this day. None means now.
        """
        return tuple(
            invoice for invoice in self.invoices(customer_id, on) if is_open(self.open_amount(invoice.number, on))
        )

    def balance(self, customer_id: str, on: date | None = None) -> Decimal:
        """Return what a customer owes: invoiced, less credited, less paid.

        The result is negative when the customer has unapplied credit. Small
        amounts that are left on invoices count in full.
        """
        invoiced = sum_amounts(invoice.total for invoice in self.invoices(customer_id, on))
        credited = sum_amounts(note.total for note in self.credit_notes(customer_id) if on is None or note.issue_date <= on)
        paid = sum_amounts(
            payment.amount for payment in self.payments(customer_id) if on is None or payment.received_on <= on
        )
        return invoiced - credited - paid

    def unapplied_credit(self, customer_id: str) -> Decimal:
        """Return the money of a customer that no invoice took: payments and credit notes not set against invoices."""
        received = sum_amounts(payment.amount for payment in self.payments(customer_id)) + sum_amounts(
            note.total for note in self.credit_notes(customer_id)
        )
        applied = sum_amounts(
            item.amount for item in self._applied if self.invoice(item.invoice_number).customer.customer_id == customer_id
        )
        return received - applied

    def _apply(self, invoice_number: str, amount: Decimal, on: date) -> None:
        """Set up to amount of a credit note against an invoice, never more than the invoice has open."""
        portion = min(amount, self.open_amount(invoice_number))
        if portion:
            self._applied.append(_Applied(invoice_number, portion, on))
