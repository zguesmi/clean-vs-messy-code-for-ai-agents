"""The ledger: invoices, credit notes and payments of all customers."""

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date
from decimal import Decimal

from invoicing.core.dates import ReportPeriod, days_between
from invoicing.core.errors import PaymentError
from invoicing.core.money import ZERO, sum_amounts
from invoicing.core.numbering import next_number_after
from invoicing.credit_notes.credit_note import CreditNote
from invoicing.invoices.invoice import Invoice, InvoiceStatus
from invoicing.payments.allocation import (
    Allocation,
    AllocationStrategy,
    Candidate,
    PlannedPayment,
    allocate_with_target,
    apply_to_plan,
    Reconciliation,
    build_payment_plan,
    plan_status,
    reconcile,
)
from invoicing.payments.balances import is_open, open_amount, payment_delay_days, payment_status
from invoicing.payments.payment import DirectDebitMandate, Payment, PaymentMethod, Refund


@dataclass(frozen=True)
class _Applied:
    """Money of a payment or credit note that was set against one invoice on one day."""

    invoice_number: str
    amount: Decimal
    on: date


@dataclass(frozen=True)
class WriteOff:
    """The open amount of an invoice that the business gave up on."""

    invoice_number: str
    amount: Decimal
    written_off_on: date
    reason: str


@dataclass(frozen=True)
class LedgerEvent:
    """One entry of the audit trail: something that was recorded, on the day it happened."""

    day: date
    kind: str
    reference: str
    customer_id: str
    amount: Decimal


class Ledger:
    """Everything that was invoiced, credited and paid.

    Record documents in the order they happen. A credit note that names an
    invoice is set against it at once. A payment is spread over the open
    invoices of its customer, oldest first. Money that finds no open invoice
    stays as unapplied credit of the customer. Unapplied credit can be set
    against invoices later or be paid back as a refund.

    Every recording adds an event to the audit trail, which lists them in the
    order recorded.
    """

    def __init__(self) -> None:
        self._invoices: dict[str, Invoice] = {}
        self._credit_notes: dict[str, CreditNote] = {}
        self._payments: list[Payment] = []
        self._refunds: list[Refund] = []
        self._write_offs: list[WriteOff] = []
        self._applied: list[_Applied] = []
        self._disputes: dict[str, str] = {}
        self._reminders: dict[str, list[tuple[int, date]]] = {}
        self._events: list[LedgerEvent] = []
        self._plans: dict[str, tuple[PlannedPayment, ...]] = {}
        self._closed_through: date | None = None

    def close_period(self, through: date) -> None:
        """Close the books up to and including a day.

        After that, no document dated on or before the day can be recorded,
        so reports for closed periods do not change. The books can only be
        closed further, never opened again.

        Raise PaymentError if the ledger is closed past that day already.
        """
        if self._closed_through is not None and through < self._closed_through:
            raise PaymentError(f"books are closed through {self._closed_through} already")
        self._closed_through = through

    @property
    def closed_through(self) -> date | None:
        """The last day of the closed period, or None while the books are open."""
        return self._closed_through

    def _require_open_books(self, day: date, what: str) -> None:
        if self._closed_through is not None and day <= self._closed_through:
            raise PaymentError(f"cannot record {what} dated {day}: books are closed through {self._closed_through}")

    def record_invoice(self, invoice: Invoice) -> None:
        """Record an invoice. It needs a customer and a number that the ledger has not seen."""
        self._require_open_books(invoice.issue_date, f"invoice {invoice.number}")
        if invoice.customer is None:
            raise PaymentError("an invoice needs a customer to enter the ledger")
        if not invoice.number:
            raise PaymentError("an invoice needs a number to enter the ledger")
        if invoice.status is InvoiceStatus.VOID:
            raise PaymentError(f"invoice {invoice.number} is void")
        if invoice.number in self._invoices:
            raise PaymentError(f"ledger has invoice {invoice.number} already")
        self._invoices[invoice.number] = invoice
        self._log(invoice.issue_date, "invoice", invoice.number, invoice.customer.customer_id, invoice.total)

    def record_credit_note(self, credit_note: CreditNote) -> None:
        """Record a credit note and set it against its invoice, up to what the invoice still owes.

        Raise PaymentError if the note has no customer or number, repeats a
        number, or names an invoice that the ledger does not have or that
        belongs to another customer.
        """
        self._require_open_books(credit_note.issue_date, f"credit note {credit_note.number}")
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
        self._log(credit_note.issue_date, "credit note", credit_note.number, credit_note.customer.customer_id, credit_note.total)

    def record_payment(
        self, payment: Payment, strategy: AllocationStrategy = AllocationStrategy.OLDEST_FIRST
    ) -> tuple[Allocation, ...]:
        """Record a payment and return how it was spread over invoices.

        The payment goes to the invoices of its customer that were issued on
        or before the day it was received. The invoice it names comes first.
        The strategy orders the others, oldest first by default.
        """
        self._require_open_books(payment.received_on, "a payment")
        allocations = allocate_with_target(
            payment.amount, self._candidates(payment.customer_id, payment.received_on), strategy, payment.invoice_number
        )
        self._payments.append(payment)
        for allocation in allocations:
            self._applied.append(_Applied(allocation.invoice_number, allocation.amount, payment.received_on))
        self._log(payment.received_on, "payment", payment.reference, payment.customer_id, payment.amount)
        return allocations

    def reconcile(self, payments: Sequence[Payment], on: date | None = None) -> Reconciliation:
        """Match incoming payments to the open invoices of the ledger without recording them.

        The invoices considered are those open on the day, or now without a
        day. Use the matches to fill in invoice_number before recording the payments.
        """
        open_invoices = [
            (invoice.number, invoice.customer.customer_id, self.open_amount(invoice.number, on))
            for invoice in self.open_invoices(on=on)
        ]
        return reconcile(payments, open_invoices)

    def direct_debit_run(self, mandates: Sequence[DirectDebitMandate], on: date) -> tuple[Payment, ...]:
        """Collect the invoices that are due on a day from customers who gave a direct debit mandate.

        Each open invoice of a customer with a valid mandate that is due on
        or before the day is collected with one payment of its open amount,
        earliest due date first. The payments of one customer stop at the
        maximum of the mandate. Disputed invoices are left out. The payments
        are recorded and returned.
        """
        collected = []
        for mandate in mandates:
            if not mandate.is_valid_on(on):
                continue
            room = mandate.max_amount
            due = sorted(
                (
                    invoice
                    for invoice in self.open_invoices(mandate.customer_id, on)
                    if invoice.due_date <= on and not self.is_disputed(invoice.number)
                ),
                key=lambda invoice: invoice.due_date,
            )
            for invoice in due:
                amount = self.open_amount(invoice.number, on)
                if room is not None:
                    amount = min(amount, room)
                if not is_open(amount):
                    break
                payment = Payment(
                    mandate.customer_id,
                    amount,
                    on,
                    reference=f"Direct debit {mandate.iban[-4:]}",
                    method=PaymentMethod.DIRECT_DEBIT,
                    invoice_number=invoice.number,
                )
                self.record_payment(payment)
                collected.append(payment)
                if room is not None:
                    room -= amount
        return tuple(collected)

    def as_of(self, day: date) -> "Ledger":
        """Return a new ledger with the documents that existed on a day: invoices, credit notes and payments dated on or before it.

        The documents are recorded again in date order, payments with the
        allocation of the day they came in. Refunds, write-offs, disputes and
        reminders are not copied. Use it to run reports as the books stood.
        """
        copy = Ledger()
        events = [(invoice.issue_date, 0, invoice) for invoice in self._invoices.values() if invoice.issue_date <= day]
        events += [(note.issue_date, 1, note) for note in self._credit_notes.values() if note.issue_date <= day]
        events += [(payment.received_on, 2, payment) for payment in self._payments if payment.received_on <= day]
        for _, kind, item in sorted(events, key=lambda event: (event[0], event[1])):
            if kind == 0:
                copy.record_invoice(item)
            elif kind == 1:
                copy.record_credit_note(item)
            else:
                copy.record_payment(item)
        return copy

    def merged_with(self, other: "Ledger") -> "Ledger":
        """Return a new ledger with the documents of both, for example after a business was bought.

        Raise PaymentError if both ledgers have an invoice or credit note
        with the same number. Payments of both are kept, in date order.
        """
        clash = sorted((set(self._invoices) & set(other._invoices)) | (set(self._credit_notes) & set(other._credit_notes)))
        if clash:
            raise PaymentError(f"both ledgers have the number {clash[0]}")
        combined = Ledger()
        invoices = [*self._invoices.values(), *other._invoices.values()]
        notes = [*self._credit_notes.values(), *other._credit_notes.values()]
        payments = [*self._payments, *other._payments]
        events = [(i.issue_date, 0, i) for i in invoices] + [(n.issue_date, 1, n) for n in notes] + [(p.received_on, 2, p) for p in payments]
        for _, kind, item in sorted(events, key=lambda event: (event[0], event[1])):
            (combined.record_invoice if kind == 0 else combined.record_credit_note if kind == 1 else combined.record_payment)(item)
        return combined

    def record_refund(self, refund: Refund) -> None:
        """Pay unapplied credit back to a customer.

        Raise PaymentError if the refund is more than the unapplied credit of the customer.
        """
        self._require_open_books(refund.refunded_on, "a refund")
        available = self.unapplied_credit(refund.customer_id)
        if refund.amount > available:
            raise PaymentError(f"refund {refund.amount} is more than the unapplied credit {available} of {refund.customer_id}")
        self._refunds.append(refund)
        self._log(refund.refunded_on, "refund", refund.reference, refund.customer_id, refund.amount)

    def apply_credit(
        self, customer_id: str, on: date, strategy: AllocationStrategy = AllocationStrategy.OLDEST_FIRST
    ) -> tuple[Allocation, ...]:
        """Set the unapplied credit of a customer against the invoices that are open on a day.

        Returns how the credit was spread. It is empty when there is no
        credit or no open invoice.
        """
        credit = self.unapplied_credit(customer_id)
        if credit <= 0:
            return ()
        allocations = allocate_with_target(credit, self._candidates(customer_id, on), strategy)
        for allocation in allocations:
            self._applied.append(_Applied(allocation.invoice_number, allocation.amount, on))
        return allocations

    def write_off(self, invoice_number: str, on: date, reason: str) -> WriteOff:
        """Give up on what is still open on an invoice and return the write-off.

        Raise PaymentError if the invoice has nothing open or no reason is given.
        """
        self._require_open_books(on, "a write-off")
        if not reason.strip():
            raise PaymentError("a write-off needs a reason")
        amount = self.open_amount(invoice_number, on)
        if not is_open(amount):
            raise PaymentError(f"invoice {invoice_number} has nothing open to write off")
        self._applied.append(_Applied(invoice_number, amount, on))
        write_off = WriteOff(invoice_number, amount, on, reason.strip())
        self._write_offs.append(write_off)
        self._log(on, "write-off", invoice_number, self.invoice(invoice_number).customer.customer_id, amount)
        return write_off

    def agree_payment_plan(self, invoice_number: str, count: int, first_due: date, on: date) -> tuple[PlannedPayment, ...]:
        """Agree with a customer to pay what is open on an invoice in monthly payments.

        The plan splits the open amount of the day into count payments, the
        first due on first_due. Money that reaches the invoice later settles
        the payments in order. Reminders skip an invoice with a plan that is
        not behind.

        Raises:
            PaymentError: If the invoice has nothing open or already has a plan.
        """
        amount = self.open_amount(invoice_number, on)
        if not is_open(amount):
            raise PaymentError(f"invoice {invoice_number} has nothing open to put on a plan")
        if invoice_number in self._plans:
            raise PaymentError(f"invoice {invoice_number} has a payment plan already")
        plan = build_payment_plan(amount, count, first_due)
        self._plans[invoice_number] = plan
        self._log(on, "payment plan", invoice_number, self.invoice(invoice_number).customer.customer_id, amount)
        return plan

    def payment_plan(self, invoice_number: str, on: date | None = None) -> tuple[PlannedPayment, ...]:
        """Return the payment plan of an invoice with what is paid towards it, or an empty tuple without a plan.

        What counts as paid is the money that reached the invoice after the plan was agreed, as the books stood on the day.
        """
        plan = self._plans.get(invoice_number)
        if plan is None:
            return ()
        agreed_open = sum_amounts(item.amount for item in plan)
        paid_so_far = agreed_open - self.open_amount(invoice_number, on)
        return apply_to_plan(plan, max(paid_so_far, ZERO))

    def has_plan_in_good_standing(self, invoice_number: str, on: date) -> bool:
        """Return True if the invoice has a payment plan with no payment behind on a day."""
        plan = self.payment_plan(invoice_number, on)
        return bool(plan) and plan_status(plan, on) != "behind"

    def dispute(self, invoice_number: str, on: date, reason: str) -> None:
        """Mark an invoice as disputed by the customer. Disputed invoices get no reminders.

        Raise PaymentError if the invoice is unknown, already disputed, or no reason is given.
        """
        invoice = self.invoice(invoice_number)
        if invoice_number in self._disputes:
            raise PaymentError(f"invoice {invoice_number} is disputed already")
        if not reason.strip():
            raise PaymentError("a dispute needs a reason")
        self._disputes[invoice_number] = reason.strip()
        self._log(on, "dispute", invoice_number, invoice.customer.customer_id, ZERO)

    def resolve_dispute(self, invoice_number: str, on: date) -> None:
        """Close a dispute. Raise PaymentError if the invoice is not disputed."""
        invoice = self.invoice(invoice_number)
        if self._disputes.pop(invoice_number, None) is None:
            raise PaymentError(f"invoice {invoice_number} is not disputed")
        self._log(on, "dispute resolved", invoice_number, invoice.customer.customer_id, ZERO)

    def is_disputed(self, invoice_number: str) -> bool:
        return invoice_number in self._disputes

    def dispute_reason(self, invoice_number: str) -> str:
        """Return why an invoice is disputed. Empty when it is not."""
        return self._disputes.get(invoice_number, "")

    def record_reminder_sent(self, invoice_number: str, level: int, on: date) -> None:
        """Remember that a reminder of a level went out. Raise PaymentError for an unknown invoice."""
        invoice = self.invoice(invoice_number)
        self._reminders.setdefault(invoice_number, []).append((level, on))
        self._log(on, "reminder", invoice_number, invoice.customer.customer_id, ZERO)

    def reminders_sent(self, invoice_number: str) -> tuple[tuple[int, date], ...]:
        """Return the reminders sent for an invoice as pairs of level and day, in the order sent."""
        return tuple(self._reminders.get(invoice_number, ()))

    def last_reminder_level(self, invoice_number: str) -> int:
        """Return the highest reminder level sent for an invoice. Zero when none went out."""
        return max((level for level, _ in self._reminders.get(invoice_number, [])), default=0)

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

    def payments_between(self, period: ReportPeriod) -> tuple[Payment, ...]:
        """Return the payments received in a period, ends included, in the order recorded."""
        return tuple(payment for payment in self._payments if period.contains(payment.received_on))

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

    def refunds(self, customer_id: str | None = None) -> tuple[Refund, ...]:
        """Return recorded refunds in the order recorded. None means all customers."""
        return tuple(refund for refund in self._refunds if customer_id is None or refund.customer_id == customer_id)

    def write_offs(self) -> tuple[WriteOff, ...]:
        """Return all write-offs in the order recorded."""
        return tuple(self._write_offs)

    def events(self, customer_id: str | None = None) -> tuple[LedgerEvent, ...]:
        """Return the audit trail in the order recorded. With a customer ID, only the events of that customer."""
        return tuple(event for event in self._events if customer_id is None or event.customer_id == customer_id)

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

    def receivables(self, on: date | None = None) -> Decimal:
        """Return everything customers owe on invoices on a day, without credit that is not set against an invoice."""
        return sum_amounts(self.open_amount(invoice.number, on) for invoice in self.open_invoices(on=on))

    def oldest_open_invoice(self, customer_id: str | None = None, on: date | None = None) -> Invoice | None:
        """Return the open invoice with the earliest issue date, or None when nothing is open."""
        open_invoices = self.open_invoices(customer_id, on)
        return open_invoices[0] if open_invoices else None

    def largest_open_invoice(self, customer_id: str | None = None, on: date | None = None) -> Invoice | None:
        """Return the invoice with the highest open amount, the older one on a tie, or None when nothing is open."""
        open_invoices = self.open_invoices(customer_id, on)
        if not open_invoices:
            return None
        return max(open_invoices, key=lambda invoice: self.open_amount(invoice.number, on))

    def standing(self, invoice_number: str, on: date | None = None) -> str:
        """Return "paid", "partly paid" or "unpaid" for an invoice, as the books stood on a day."""
        invoice = self.invoice(invoice_number)
        return payment_status(invoice.total, self.open_amount(invoice_number, on))

    def paid_on(self, invoice_number: str) -> date | None:
        """Return the day the last money reached an invoice, or None while it still has money to pay."""
        if is_open(self.open_amount(invoice_number)):
            return None
        days = [item.on for item in self._applied if item.invoice_number == invoice_number]
        return max(days) if days else self.invoice(invoice_number).issue_date

    def days_to_pay(self, invoice_number: str) -> int | None:
        """Return the days from issue to the day the invoice was settled, or None while it is open."""
        settled = self.paid_on(invoice_number)
        if settled is None:
            return None
        return max(days_between(self.invoice(invoice_number).issue_date, settled), 0)

    def late_payment_days(self, invoice_number: str) -> int | None:
        """Return how many days after the due date an invoice was settled, or None while it is open. Zero when paid in time."""
        settled = self.paid_on(invoice_number)
        if settled is None:
            return None
        return payment_delay_days(self.invoice(invoice_number).due_date, settled)

    def average_days_to_pay(self, customer_id: str) -> Decimal | None:
        """Return the average days a customer takes to settle invoices, rounded to one decimal.

        Open invoices do not count. None when the customer has settled no invoice.
        """
        days = [self.days_to_pay(invoice.number) for invoice in self.invoices(customer_id)]
        settled = [value for value in days if value is not None]
        if not settled:
            return None
        return (Decimal(sum(settled)) / len(settled)).quantize(Decimal("0.1"))

    def balance(self, customer_id: str, on: date | None = None) -> Decimal:
        """Return what a customer owes: invoiced, less credited, less paid, plus refunded, less written off.

        The result is negative when the customer has unapplied credit. Small
        amounts that are left on invoices count in full.
        """
        invoiced = sum_amounts(invoice.total for invoice in self.invoices(customer_id, on))
        credited = sum_amounts(note.total for note in self.credit_notes(customer_id) if on is None or note.issue_date <= on)
        paid = sum_amounts(
            payment.amount for payment in self.payments(customer_id) if on is None or payment.received_on <= on
        )
        refunded = sum_amounts(
            refund.amount for refund in self.refunds(customer_id) if on is None or refund.refunded_on <= on
        )
        written_off = sum_amounts(
            item.amount
            for item in self._write_offs
            if self.invoice(item.invoice_number).customer.customer_id == customer_id
            and (on is None or item.written_off_on <= on)
        )
        return invoiced - credited - paid + refunded - written_off

    def unapplied_credit(self, customer_id: str) -> Decimal:
        """Return the money of a customer that no invoice took.

        That is the payments and credit notes not set against invoices, less
        what was refunded.
        """
        received = sum_amounts(payment.amount for payment in self.payments(customer_id)) + sum_amounts(
            note.total for note in self.credit_notes(customer_id)
        )
        applied = sum_amounts(
            item.amount for item in self._applied if self.invoice(item.invoice_number).customer.customer_id == customer_id
        )
        written_off = sum_amounts(
            item.amount for item in self._write_offs if self.invoice(item.invoice_number).customer.customer_id == customer_id
        )
        refunded = sum_amounts(refund.amount for refund in self.refunds(customer_id))
        return received - (applied - written_off) - refunded

    def _candidates(self, customer_id: str, on: date) -> list[Candidate]:
        return [
            Candidate(invoice.number, self.open_amount(invoice.number), invoice.issue_date, invoice.due_date)
            for invoice in self.invoices(customer_id, on)
        ]

    def _apply(self, invoice_number: str, amount: Decimal, on: date) -> None:
        """Set up to amount of a credit note against an invoice, never more than the invoice has open."""
        portion = min(amount, self.open_amount(invoice_number))
        if portion:
            self._applied.append(_Applied(invoice_number, portion, on))

    def _log(self, day: date, kind: str, reference: str, customer_id: str, amount: Decimal) -> None:
        self._events.append(LedgerEvent(day, kind, reference, customer_id, amount))
