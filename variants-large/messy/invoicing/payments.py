from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field
from datetime import date, timedelta
from decimal import Decimal
from enum import Enum

from invoicing.utils import (
    HUNDRED,
    ReportPeriod,
    ZERO,
    add_months,
    allocate_amount,
    days_between,
    format_amount,
    is_open,
    next_number_after,
    parse_amount,
    round_to_cents,
    split_amount,
    sum_amounts,
    to_positive,
)
from invoicing.models import PaymentError, join_sections, plural, summary_row, text_table, wrap
from invoicing.invoice import CreditNote, Invoice, InvoiceStatus
from invoicing.subscriptions import Subscription


class PaymentMethod(Enum):
    """How a customer paid. Card payments and direct debits cost the business a processing fee."""

    BANK_TRANSFER = "bank transfer"
    CARD = "card"
    DIRECT_DEBIT = "direct debit"
    CASH = "cash"
    CHEQUE = "cheque"


# Processing fee per method: a share of the amount in percent, and a fixed fee per payment.
PROCESSING_FEES = {
    PaymentMethod.BANK_TRANSFER: (ZERO, ZERO),
    PaymentMethod.CARD: (Decimal("2.9"), Decimal("0.30")),
    PaymentMethod.DIRECT_DEBIT: (Decimal("0.8"), ZERO),
    PaymentMethod.CASH: (ZERO, ZERO),
    PaymentMethod.CHEQUE: (ZERO, Decimal("1.00")),
}


@dataclass(frozen=True)
class Payment:
    """Money a customer paid on one day.

    reference is free text that links the payment to a bank booking. method
    says how the customer paid. invoice_number names the invoice the customer
    meant to pay. The ledger settles that invoice first.
    """

    customer_id: str
    amount: Decimal
    received_on: date
    reference: str = field(default="", kw_only=True)
    method: PaymentMethod = field(default=PaymentMethod.BANK_TRANSFER, kw_only=True)
    invoice_number: str = field(default="", kw_only=True)

    def __post_init__(self) -> None:
        customer_id = self.customer_id.strip()
        if not customer_id:
            raise ValueError("customer_id must not be empty")
        object.__setattr__(self, "customer_id", customer_id)
        object.__setattr__(self, "amount", to_positive(self.amount, "amount"))
        object.__setattr__(self, "reference", self.reference.strip())
        object.__setattr__(self, "invoice_number", self.invoice_number.strip())

    def to_dict(self) -> dict[str, object]:
        """Return the payment as a dict of plain values. from_dict reads it back."""
        return {
            "customer_id": self.customer_id,
            "amount": str(self.amount),
            "received_on": self.received_on.isoformat(),
            "reference": self.reference,
            "method": self.method.value,
            "invoice_number": self.invoice_number,
        }

    @classmethod
    def from_dict(cls, data: dict[str, object]) -> "Payment":
        """Make a payment from the dict that to_dict gives.

        Raises:
            ValueError: If customer_id, amount or received_on is missing, or a value is not valid.
        """
        for field in ("customer_id", "amount", "received_on"):
            if field not in data:
                raise ValueError(f"payment is missing {field}")
        return cls(
            str(data["customer_id"]),
            Decimal(str(data["amount"])),
            date.fromisoformat(str(data["received_on"])),
            reference=str(data.get("reference", "")),
            method=PaymentMethod(str(data.get("method", PaymentMethod.BANK_TRANSFER.value))),
            invoice_number=str(data.get("invoice_number", "")),
        )

    @property
    def processing_fee(self) -> Decimal:
        """What the payment costs the business to receive, rounded to cents."""
        percent, fixed = PROCESSING_FEES[self.method]
        return round_to_cents(self.amount * percent / HUNDRED) + fixed

    @property
    def net_amount(self) -> Decimal:
        """What the business keeps of the payment: the amount less the processing fee."""
        return self.amount - self.processing_fee


@dataclass(frozen=True)
class Refund:
    """Money paid back to a customer on one day. It is taken from the customer's unapplied credit."""

    customer_id: str
    amount: Decimal
    refunded_on: date
    reference: str = field(default="", kw_only=True)

    def __post_init__(self) -> None:
        customer_id = self.customer_id.strip()
        if not customer_id:
            raise ValueError("customer_id must not be empty")
        object.__setattr__(self, "customer_id", customer_id)
        object.__setattr__(self, "amount", to_positive(self.amount, "amount"))
        object.__setattr__(self, "reference", self.reference.strip())


@dataclass(frozen=True)
class BankLineError:
    """A line of a bank statement that could not be read. line counts from 1."""

    line: int
    text: str
    message: str


@dataclass(frozen=True)
class BankImport:
    """The payments read from a bank statement and the lines that were left out."""

    payments: tuple[Payment, ...]
    errors: tuple[BankLineError, ...]


def parse_bank_statement(text: str, separator: str = ";") -> BankImport:
    """Read payments from the lines of a bank statement.

    Each line has the fields date, customer ID, amount, reference, invoice
    number and method, separated by the separator. The last three are
    optional. The date is ISO, such as 2026-03-20. The amount has a dot as
    decimal mark. The method is the name of a payment method in any case,
    such as "card". Blank lines and lines that start with # are skipped. A
    bad line does not stop the import.
    """
    payments = []
    errors = []
    for number, raw in enumerate(text.splitlines(), start=1):
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        try:
            payments.append(_payment_from_fields([field.strip() for field in line.split(separator)]))
        except (ValueError, TypeError) as error:
            errors.append(BankLineError(number, line, str(error)))
    return BankImport(tuple(payments), tuple(errors))


def _payment_from_fields(fields: list[str]) -> Payment:
    if len(fields) < 3:
        raise ValueError("a line needs at least a date, a customer ID and an amount")
    day = date.fromisoformat(fields[0])
    amount = parse_amount(fields[2])
    reference = fields[3] if len(fields) > 3 else ""
    invoice_number = fields[4] if len(fields) > 4 else ""
    method = PaymentMethod.BANK_TRANSFER
    if len(fields) > 5 and fields[5]:
        try:
            method = PaymentMethod(fields[5].lower())
        except ValueError:
            raise ValueError(f"unknown payment method {fields[5]!r}") from None
    return Payment(fields[1], amount, day, reference=reference, method=method, invoice_number=invoice_number)


# Length of an IBAN by country: the countries the library knows.
IBAN_LENGTHS = {
    "AT": 20, "BE": 16, "CH": 21, "DE": 22, "DK": 18, "ES": 24, "FI": 18, "FR": 27,
    "GB": 22, "IE": 22, "IT": 27, "LU": 20, "NL": 18, "NO": 15, "PL": 28, "PT": 25, "SE": 24,
}


def normalize_iban(text: str) -> str:
    """Return an IBAN without spaces, in upper case. The text is not checked."""
    return "".join(text.split()).upper()


def is_valid_iban(text: str) -> bool:
    """Return True if the text is an IBAN with the right length for its country and a correct check number.

    Spaces and case do not matter. The check moves the first four characters
    to the end, writes letters as numbers (A is 10) and needs the remainder
    of division by 97 to be 1.
    """
    iban = normalize_iban(text)
    if len(iban) < 5 or not iban.isalnum() or not iban[:2].isalpha() or not iban[2:4].isdigit():
        return False
    expected = IBAN_LENGTHS.get(iban[:2])
    if expected is not None and len(iban) != expected:
        return False
    moved = iban[4:] + iban[:4]
    digits = "".join(str(int(character, 36)) for character in moved)
    return int(digits) % 97 == 1


def format_iban(text: str) -> str:
    """Return an IBAN in groups of four characters, as it is printed. Raise ValueError if it is not valid."""
    if not is_valid_iban(text):
        raise ValueError(f"not a valid IBAN: {text!r}")
    iban = normalize_iban(text)
    return " ".join(iban[index : index + 4] for index in range(0, len(iban), 4))


@dataclass(frozen=True)
class DirectDebitMandate:
    """A customer's permission to collect invoices from a bank account.

    The mandate is valid from signed_on on. It stops on revoked_on, if set.
    max_amount limits what one collection may take. None means no limit.
    """

    customer_id: str
    iban: str
    signed_on: date
    revoked_on: date | None = None
    max_amount: Decimal | None = None

    def __post_init__(self) -> None:
        customer_id = self.customer_id.strip()
        if not customer_id:
            raise ValueError("customer_id must not be empty")
        if not is_valid_iban(self.iban):
            raise ValueError(f"not a valid IBAN: {self.iban!r}")
        if self.revoked_on is not None and self.revoked_on < self.signed_on:
            raise ValueError("a mandate cannot be revoked before it is signed")
        object.__setattr__(self, "customer_id", customer_id)
        object.__setattr__(self, "iban", normalize_iban(self.iban))
        if self.max_amount is not None:
            object.__setattr__(self, "max_amount", to_positive(self.max_amount, "max_amount"))

    def is_valid_on(self, day: date) -> bool:
        """Return True if collections may be made on a day: the mandate is signed and not revoked."""
        return day >= self.signed_on and (self.revoked_on is None or day < self.revoked_on)

    def revoke(self, on: date) -> "DirectDebitMandate":
        """Return a copy of the mandate that stops on a day."""
        return DirectDebitMandate(self.customer_id, self.iban, self.signed_on, on, self.max_amount)


def open_amount(invoice_total: Decimal, allocated: Decimal) -> Decimal:
    """Return what is still to pay on an invoice.

    Args:
        invoice_total: The total of the invoice.
        allocated: The payments and credit notes allocated to the invoice.
    """
    return invoice_total - allocated


def payment_status(invoice_total: Decimal, amount_open: Decimal) -> str:
    """Return "paid", "partly paid" or "unpaid" for an invoice with this open amount.

    An invoice that has no money to pay is paid, also when its total is zero.
    """
    if not is_open(amount_open):
        return "paid"
    if amount_open < invoice_total:
        return "partly paid"
    return "unpaid"


def paid_fraction(invoice_total: Decimal, amount_open: Decimal) -> Decimal:
    """Return the share of an invoice that is paid, from 0 to 1. An invoice of zero is fully paid."""
    if invoice_total <= 0:
        return Decimal("1")
    return min(max((invoice_total - amount_open) / invoice_total, ZERO), Decimal("1"))


def days_sales_outstanding(open_total: Decimal, revenue: Decimal, days: int) -> Decimal | None:
    """Return how many days of sales are still unpaid, rounded to one decimal.

    Args:
        open_total: Everything customers owe.
        revenue: What was invoiced over the last days days.
        days: The length of the period that revenue covers.

    Returns:
        None when there was no revenue, so the figure has no meaning.
    """
    if revenue <= 0:
        return None
    return (open_total / revenue * days).quantize(Decimal("0.1"))


def weighted_average_age(open_items: Sequence[tuple[Decimal, int]]) -> Decimal | None:
    """Return the average age in days of what is open, weighted by the open amounts, to one decimal.

    Args:
        open_items: Pairs of the open amount and the age in days of each open invoice.

    Returns:
        None when nothing is open.
    """
    total = sum((amount for amount, _ in open_items), ZERO)
    if total <= 0:
        return None
    return (sum((amount * age for amount, age in open_items), ZERO) / total).quantize(Decimal("0.1"))


def collection_effectiveness(
    opening_open: Decimal, billed: Decimal, closing_open: Decimal, closing_current: Decimal
) -> Decimal | None:
    """Return the collection effectiveness index of a period, in percent to one decimal.

    The index compares what was collected with what could have been
    collected. 100 means that everything collectible was collected.

    Args:
        opening_open: What was open when the period started.
        billed: What was invoiced during the period.
        closing_open: What is open when the period ends.
        closing_current: The part of closing_open that is not yet due.

    Returns:
        None when nothing was collectible.
    """
    collectible = opening_open + billed - closing_current
    if collectible <= 0:
        return None
    collected = opening_open + billed - closing_open
    return (collected / collectible * 100).quantize(Decimal("0.1"))


def credit_utilization(open_total: Decimal, limit: Decimal) -> Decimal | None:
    """Return how much of a credit limit is used by what is open, as a fraction to four decimals. None for a limit of zero."""
    if limit <= 0:
        return None
    return (open_total / limit).quantize(Decimal("0.0001"))


def is_overdue(due: date, on: date, amount: Decimal) -> bool:
    """Return True if an invoice with this open amount is past its due date on a day.

    An invoice that has no money to pay is never overdue, however late it
    was paid. The due date itself is not overdue.
    """
    return is_open(amount) and on > due


def payment_delay_days(due: date, paid_on: date) -> int:
    """Return how many days after the due date money arrived. Zero when it arrived on the due date or before."""
    return max((paid_on - due).days, 0)


def days_early(due: date, paid_on: date) -> int:
    """Return how many days before the due date money arrived. Zero when it arrived on the due date or later."""
    return max((due - paid_on).days, 0)


@dataclass(frozen=True)
class Allocation:
    """Part of a payment that was applied to one invoice."""

    invoice_number: str
    amount: Decimal


@dataclass(frozen=True)
class Candidate:
    """An invoice that can take money, with what the ordering rules need to know."""

    invoice_number: str
    open_amount: Decimal
    issue_date: date
    due_date: date


class AllocationStrategy(Enum):
    """The order in which a payment settles invoices.

    OLDEST_FIRST settles by issue date, which is what most customers expect.
    EARLIEST_DUE_FIRST settles by due date. LARGEST_FIRST and SMALLEST_FIRST
    settle by open amount. Invoices that tie keep the order they came in.
    PRO_RATA does not settle one invoice after the other: it spreads the
    payment over all open invoices in proportion to their open amounts.
    """

    OLDEST_FIRST = "oldest first"
    EARLIEST_DUE_FIRST = "earliest due first"
    LARGEST_FIRST = "largest first"
    SMALLEST_FIRST = "smallest first"
    PRO_RATA = "pro rata"


def order_candidates(candidates: Sequence[Candidate], strategy: AllocationStrategy) -> list[Candidate]:
    """Return the candidates in the order a strategy settles them. The input order breaks ties."""
    if strategy in (AllocationStrategy.OLDEST_FIRST, AllocationStrategy.PRO_RATA):
        return sorted(candidates, key=lambda candidate: candidate.issue_date)
    if strategy is AllocationStrategy.EARLIEST_DUE_FIRST:
        return sorted(candidates, key=lambda candidate: candidate.due_date)
    if strategy is AllocationStrategy.LARGEST_FIRST:
        return sorted(candidates, key=lambda candidate: candidate.open_amount, reverse=True)
    return sorted(candidates, key=lambda candidate: candidate.open_amount)


def allocate_payment(amount: Decimal, open_amounts: Sequence[tuple[str, Decimal]]) -> tuple[Allocation, ...]:
    """Spread a payment over invoices in the order given.

    Each invoice gets what it still has to pay, or what is left of the
    payment, whichever is less. Invoices with nothing to pay get no
    allocation. What is left after the last invoice is not allocated.

    Args:
        amount: The amount to spread.
        open_amounts: Invoice number and open amount, in the order to settle them.
    """
    remaining = amount
    allocations = []
    for invoice_number, open_amount in open_amounts:
        portion = min(remaining, open_amount)
        if portion > 0:
            allocations.append(Allocation(invoice_number, portion))
            remaining -= portion
    return tuple(allocations)


def allocate_with_target(
    amount: Decimal,
    candidates: Sequence[Candidate],
    strategy: AllocationStrategy,
    target: str = "",
) -> tuple[Allocation, ...]:
    """Spread a payment that may name the invoice it is meant for.

    The named invoice is settled first, if it is among the candidates. What
    is left goes to the other invoices in the order of the strategy.
    """
    ordered = order_candidates(candidates, strategy)
    ordered.sort(key=lambda candidate: candidate.invoice_number != target)
    if strategy is AllocationStrategy.PRO_RATA:
        return _allocate_pro_rata(amount, ordered, target)
    return allocate_payment(amount, [(candidate.invoice_number, candidate.open_amount) for candidate in ordered])


@dataclass(frozen=True)
class PlannedPayment:
    """One payment that a payment plan expects, and what has been paid towards it."""

    number: int
    due_date: date
    amount: Decimal
    paid: Decimal

    @property
    def outstanding(self) -> Decimal:
        return self.amount - self.paid

    @property
    def is_settled(self) -> bool:
        return self.paid >= self.amount


def build_payment_plan(total: Decimal, count: int, first_due: date, months_between_payments: int = 1) -> tuple[PlannedPayment, ...]:
    """Split an amount into a plan of equal payments, a fixed number of months apart.

    Leftover cents go to the first payments, so the payments add up to the amount.

    Raises:
        ValueError: If count or the months between payments is below one, or total is negative.
    """
    if months_between_payments < 1:
        raise ValueError("months_between_payments must be at least 1")
    amounts = split_amount(total, count)
    return tuple(
        PlannedPayment(number, add_months(first_due, (number - 1) * months_between_payments), amount, ZERO)
        for number, amount in enumerate(amounts, start=1)
    )


def apply_to_plan(plan: Sequence[PlannedPayment], received: Decimal) -> tuple[PlannedPayment, ...]:
    """Spread received money over a plan, earliest payment first, and return the plan with what is paid.

    Money above the total of the plan is not applied. Payments that were paid before keep what they have.
    """
    remaining = received
    updated = []
    for item in plan:
        portion = min(max(remaining, ZERO), item.amount - item.paid)
        updated.append(PlannedPayment(item.number, item.due_date, item.amount, item.paid + portion))
        remaining -= portion
    return tuple(updated)


def overdue_payments(plan: Sequence[PlannedPayment], on: date) -> tuple[PlannedPayment, ...]:
    """Return the payments of a plan that are past their due date on a day and not settled."""
    return tuple(item for item in plan if item.due_date < on and not item.is_settled)


def plan_status(plan: Sequence[PlannedPayment], on: date) -> str:
    """Return "complete", "on track" or "behind" for a plan on a day.

    A plan is complete when every payment is settled and behind when a due payment is missing.
    """
    if all(item.is_settled for item in plan):
        return "complete"
    return "behind" if overdue_payments(plan, on) else "on track"


@dataclass(frozen=True)
class Match:
    """A payment and the invoice it was matched to, with the reason for the match."""

    payment: "Payment"
    invoice_number: str
    reason: str


@dataclass(frozen=True)
class Reconciliation:
    """The result of matching incoming payments to open invoices.

    matched payments name their invoice, by the invoice number or by an exact
    amount. ambiguous payments fit several invoices, and unmatched payments
    fit none, so a person has to decide.
    """

    matched: tuple[Match, ...]
    ambiguous: tuple["Payment", ...]
    unmatched: tuple["Payment", ...]


def reconcile(payments: Sequence["Payment"], open_invoices: Sequence[tuple[str, str, Decimal]]) -> Reconciliation:
    """Match payments to invoices.

    A payment that names an invoice number, in its invoice_number field or
    inside its reference text, goes to that invoice. Otherwise a payment goes
    to the one open invoice of its customer with exactly its amount. Two or
    more such invoices make it ambiguous. An invoice takes one payment.

    Args:
        payments: The payments to match.
        open_invoices: Triples of invoice number, customer ID and open amount.
    """
    available = {number: (customer_id, amount) for number, customer_id, amount in open_invoices}
    matched: list[Match] = []
    ambiguous: list = []
    unmatched: list = []
    for payment in payments:
        named = _named_invoice(payment, available)
        if named is not None:
            matched.append(Match(payment, named, "invoice number"))
            del available[named]
            continue
        same_amount = [
            number for number, (customer_id, amount) in available.items() if customer_id == payment.customer_id and amount == payment.amount
        ]
        if len(same_amount) == 1:
            matched.append(Match(payment, same_amount[0], "amount"))
            del available[same_amount[0]]
        elif same_amount:
            ambiguous.append(payment)
        else:
            unmatched.append(payment)
    return Reconciliation(tuple(matched), tuple(ambiguous), tuple(unmatched))


def _named_invoice(payment: "Payment", available: dict[str, tuple[str, Decimal]]) -> str | None:
    if payment.invoice_number in available and available[payment.invoice_number][0] == payment.customer_id:
        return payment.invoice_number
    for number, (customer_id, _) in available.items():
        if customer_id == payment.customer_id and number in payment.reference:
            return number
    return None


def _allocate_pro_rata(amount: Decimal, ordered: Sequence[Candidate], target: str) -> tuple[Allocation, ...]:
    """Pay the target invoice first, then share what is left over the other invoices by their open amounts.

    No invoice gets more than it has open. Cents that rounding leaves over go
    to the invoices with the largest open amounts first.
    """
    first = [candidate for candidate in ordered if candidate.invoice_number == target]
    allocations = list(allocate_payment(amount, [(candidate.invoice_number, candidate.open_amount) for candidate in first]))
    remaining = amount - sum((allocation.amount for allocation in allocations), ZERO)
    others = [candidate for candidate in ordered if candidate.invoice_number != target and is_open(candidate.open_amount)]
    total_open = sum((candidate.open_amount for candidate in others), ZERO)
    if remaining > 0 and total_open > 0:
        spread = min(remaining, total_open)
        shares = allocate_amount(spread, [candidate.open_amount for candidate in others])
        allocations += [Allocation(candidate.invoice_number, share) for candidate, share in zip(others, shares) if share > 0]
    return tuple(allocations)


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


# Smallest number of days overdue for each dunning level, highest level first.
LEVEL_THRESHOLDS = ((30, 3), (15, 2), (1, 1))


# Fee charged with the reminder of each level.
REMINDER_FEES = {
    1: Decimal("0.00"),
    2: Decimal("5.00"),
    3: Decimal("10.00"),
}


@dataclass(frozen=True)
class Reminder:
    """A reminder to send for one overdue invoice.

    open_amount is what the customer still owes on the invoice. It does not
    include the fee or a late fee.
    """

    invoice_number: str
    customer_id: str
    level: int
    days_overdue: int
    open_amount: Decimal
    fee: Decimal


def days_overdue(invoice: Invoice, on: date) -> int:
    """Return the days a day is past the due date of an invoice. Zero when it is not overdue."""
    return max(days_between(invoice.due_date, on), 0)


def dunning_level(invoice: Invoice, on: date) -> int:
    """Return the dunning level of an invoice on a day.

    The level is 0 while the invoice is not overdue, 1 from the first day
    overdue, 2 from 15 days and 3 from 30 days.
    """
    overdue = days_overdue(invoice, on)
    for threshold, level in LEVEL_THRESHOLDS:
        if overdue >= threshold:
            return level
    return 0


def reminder_fee(level: int) -> Decimal:
    """Return the fee of a reminder level. Raise ValueError for a level that does not exist."""
    try:
        return REMINDER_FEES[level]
    except KeyError:
        raise ValueError(f"dunning level must be 1, 2 or 3, got {level}") from None


def reminders_due(ledger: Ledger, on: date, *, skip_sent: bool = False) -> tuple[Reminder, ...]:
    """Return a reminder for every invoice that is overdue and still open on a day.

    Invoices come oldest first. The open amount is as the books stood on that
    day. Disputed invoices and invoices with a payment plan that is not behind get no reminder. With skip_sent, an invoice gets a
    reminder only when its level is above the highest level sent before.
    """
    reminders = []
    for invoice in ledger.invoices(on=on):
        amount = ledger.open_amount(invoice.number, on)
        level = dunning_level(invoice, on)
        if skip_sent and level <= ledger.last_reminder_level(invoice.number):
            continue
        if level and is_open(amount) and not ledger.is_disputed(invoice.number) and not ledger.has_plan_in_good_standing(invoice.number, on):
            reminders.append(
                Reminder(
                    invoice.number,
                    invoice.customer.customer_id,
                    level,
                    days_overdue(invoice, on),
                    amount,
                    reminder_fee(level),
                )
            )
    return tuple(reminders)


def reminder_schedule(invoice: Invoice) -> tuple[tuple[int, date], ...]:
    """Return the day each dunning level starts for an invoice, lowest level first.

    Level 1 starts the day after the due date.
    """
    return tuple(
        (level, invoice.due_date + timedelta(days=threshold))
        for threshold, level in sorted(LEVEL_THRESHOLDS, key=lambda item: item[1])
    )


def total_fees(reminders: Iterable[Reminder]) -> Decimal:
    """Return the fees of a list of reminders added up."""
    return sum_amounts(reminder.fee for reminder in reminders)


def collections_candidates(
    ledger: Ledger, on: date, *, minimum_days: int = 60, minimum_amount: Decimal = Decimal("50.00")
) -> tuple[Invoice, ...]:
    """Return the invoices to hand to collections on a day.

    An invoice qualifies when it is not disputed, has been overdue for at
    least minimum_days, and has at least minimum_amount open. Smaller amounts
    cost more to collect than they bring.
    """
    return tuple(
        invoice
        for invoice in ledger.open_invoices(on=on)
        if not ledger.is_disputed(invoice.number)
        and days_overdue(invoice, on) >= minimum_days
        and ledger.open_amount(invoice.number, on) >= minimum_amount
    )


# How each dunning level is sent. The last level goes by registered letter, so there is proof.
REMINDER_CHANNELS = {
    1: "email",
    2: "letter",
    3: "registered letter",
}


@dataclass(frozen=True)
class LevelSummary:
    """The reminders of one dunning level on a day: how many, how much is open on them and their fees."""

    level: int
    reminders: int
    open_amount: Decimal
    fees: Decimal


@dataclass(frozen=True)
class NextReminder:
    """The next level an invoice reaches and the day it reaches it."""

    invoice_number: str
    level: int
    starts_on: date
    days_to_go: int


def reminder_channel(level: int) -> str:
    """Return how a reminder of a level is sent. Raise ValueError for a level that does not exist."""
    try:
        return REMINDER_CHANNELS[level]
    except KeyError:
        raise ValueError(f"dunning level must be 1, 2 or 3, got {level}") from None


def dunning_summary(ledger: Ledger, on: date) -> tuple[LevelSummary, ...]:
    """Return one summary per dunning level, from level 1 to level 3, for the reminders due on a day.

    Levels without reminders are shown with zeros, so the result always has three entries.
    """
    reminders = reminders_due(ledger, on)
    summaries = []
    for level in sorted(REMINDER_FEES):
        selected = [reminder for reminder in reminders if reminder.level == level]
        summaries.append(
            LevelSummary(level, len(selected), sum_amounts(r.open_amount for r in selected), total_fees(selected))
        )
    return tuple(summaries)


def next_reminder(invoice: Invoice, on: date) -> NextReminder | None:
    """Return the next dunning level an invoice reaches after a day, or None when it is at the last level.

    An invoice that is not overdue yet reaches level 1 the day after its due date.
    """
    current = dunning_level(invoice, on)
    for level, starts_on in reminder_schedule(invoice):
        if level > current:
            return NextReminder(invoice.number, level, starts_on, (starts_on - on).days)
    return None


def reminders_to_send(ledger: Ledger, on: date) -> tuple[Reminder, ...]:
    """Return the reminders that should go out on a day: those not sent yet at their level.

    It is reminders_due with skip_sent, in one name. A scheduled job calls
    it every morning and then records each reminder with record_reminder_sent.
    """
    return reminders_due(ledger, on, skip_sent=True)


def send_reminders(ledger: Ledger, on: date) -> tuple[Reminder, ...]:
    """Take the reminders that should go out on a day and record each of them as sent.

    Running it twice on one day returns the reminders only once.
    """
    reminders = reminders_to_send(ledger, on)
    for reminder in reminders:
        ledger.record_reminder_sent(reminder.invoice_number, reminder.level, on)
    return reminders


def upcoming_escalations(ledger: Ledger, on: date, days_ahead: int = 7) -> tuple[NextReminder, ...]:
    """Return the open invoices that reach a higher dunning level within the next days, soonest first.

    Disputed invoices and invoices with a payment plan in good standing are left out.
    Collections staff use it to see what is about to get worse.

    Raises:
        ValueError: If days_ahead is below zero.
    """
    if days_ahead < 0:
        raise ValueError("days_ahead must not be negative")
    found = []
    for invoice in ledger.open_invoices(on=on):
        if ledger.is_disputed(invoice.number) or ledger.has_plan_in_good_standing(invoice.number, on):
            continue
        step = next_reminder(invoice, on)
        if step is not None and step.days_to_go <= days_ahead:
            found.append(step)
    return tuple(sorted(found, key=lambda step: (step.starts_on, step.invoice_number)))


def reminder_history(ledger: Ledger, invoice_number: str) -> tuple[tuple[int, date, Decimal], ...]:
    """Return the reminders sent for an invoice as triples of level, day and the fee of the level, in the order sent."""
    return tuple((level, day, reminder_fee(level)) for level, day in ledger.reminders_sent(invoice_number))


def fees_charged(ledger: Ledger, customer_id: str) -> Decimal:
    """Return the fees of all reminders sent for the invoices of a customer, at the fees of the levels now."""
    return sum_amounts(
        fee for invoice in ledger.invoices(customer_id) for _, _, fee in reminder_history(ledger, invoice.number)
    )


@dataclass(frozen=True)
class ReminderStep:
    """One step of the dunning calendar of an invoice: the level, the first day, the fee and how it is sent."""

    level: int
    starts_on: date
    fee: Decimal
    channel: str


def reminder_calendar(invoice: Invoice) -> tuple[ReminderStep, ...]:
    """Return the whole dunning plan of an invoice, level 1 first.

    It shows what a customer faces if the invoice stays unpaid: each level
    with its first day, its fee and the way it is sent.
    """
    return tuple(
        ReminderStep(level, starts_on, reminder_fee(level), reminder_channel(level)) for level, starts_on in reminder_schedule(invoice)
    )


# The title of each dunning level. Level 3 is the final notice.
LEVEL_TITLES = {
    1: "Payment reminder",
    2: "Second reminder",
    3: "Final notice",
}


# What the letter of each level says after the amounts.
LEVEL_MESSAGES = {
    1: "Our records show that this invoice is still open. Please pay it now if you have not done so already.",
    2: "We have not received payment for this invoice, although we reminded you before. Please pay now.",
    3: "This is the last reminder. If we receive no payment, we will hand the invoice to a collection agency.",
}


# Days a customer gets to pay after a reminder before the next step.
GRACE_DAYS = {1: 14, 2: 14, 3: 7}


def render_reminder(reminder: Reminder) -> str:
    """Return the reminder as text: title, invoice, days overdue, then the amounts.

    The amount due now is the open amount plus the fee of the level.
    """
    header = [
        f"{LEVEL_TITLES[reminder.level]} for invoice {reminder.invoice_number}",
        f"Customer: {reminder.customer_id}",
        f"Days overdue: {reminder.days_overdue}",
    ]
    amounts = [
        summary_row("Open amount", reminder.open_amount),
        summary_row("Reminder fee", reminder.fee),
        summary_row("Amount due now", reminder.open_amount + reminder.fee),
    ]
    return join_sections([header, amounts])


def render_reminder_letter(reminder: Reminder, sent_on: date) -> str:
    """Return the reminder as a letter: the reminder itself, a message for its level and a payment deadline.

    The deadline is the grace period of the level counted from the day the letter goes out.
    """
    deadline = sent_on + timedelta(days=GRACE_DAYS[reminder.level])
    return join_sections(
        [
            [f"Date: {sent_on.isoformat()}"],
            [render_reminder(reminder)],
            wrap(LEVEL_MESSAGES[reminder.level]),
            [f"Please pay {format_amount(reminder.open_amount + reminder.fee)} by {deadline.isoformat()}."],
        ]
    )


def render_dunning_run(reminders: Iterable[Reminder], on: date) -> str:
    """Return the reminders of a day as one table, with the number of reminders and the fees at the end."""
    reminders = list(reminders)
    if not reminders:
        return join_sections([[f"Dunning run on {on.isoformat()}"], ["No reminders due"]])
    rows = [
        [r.invoice_number, r.customer_id, str(r.level), str(r.days_overdue), format_amount(r.open_amount), format_amount(r.fee)]
        for r in reminders
    ]
    table = text_table(["Invoice", "Customer", "Level", "Days", "Open", "Fee"], rows, right_aligned={2, 3, 4, 5})
    summary = [f"{plural(len(reminders), 'reminder')}, fees {format_amount(total_fees(reminders))}"]
    return join_sections([[f"Dunning run on {on.isoformat()}"], table, summary])


def render_next_reminder(next_step: NextReminder | None) -> str:
    """Return when an invoice reaches its next dunning level, or say that it is at the last level."""
    if next_step is None:
        return "Invoice is at the last dunning level"
    return (
        f"Invoice {next_step.invoice_number} reaches level {next_step.level} ({LEVEL_TITLES[next_step.level].lower()}) "
        f"on {next_step.starts_on.isoformat()}, in {plural(next_step.days_to_go, 'day')}"
    )


def render_dunning_summary(summaries: Iterable[LevelSummary], on: date) -> str:
    """Return the reminders of a day by level as a table: how many, what is open on them and the fees."""
    summaries = list(summaries)
    rows = [
        [f"{s.level} {LEVEL_TITLES[s.level]}", str(s.reminders), format_amount(s.open_amount), format_amount(s.fees)]
        for s in summaries
    ]
    rows.append(["Total", str(sum(s.reminders for s in summaries)), format_amount(sum((s.open_amount for s in summaries), Decimal("0.00"))), format_amount(sum((s.fees for s in summaries), Decimal("0.00")))])
    return join_sections([[f"Dunning on {on.isoformat()}"], text_table(["Level", "Reminders", "Open", "Fees"], rows, right_aligned={1, 2, 3})])


def render_reminder_email(reminder: Reminder, customer_name: str, sent_on: date) -> str:
    """Return a reminder as an email: a subject line, a blank line and the body.

    The body greets the customer by name, gives the amounts, the message of
    the level and the day by which to pay.
    """
    deadline = sent_on + timedelta(days=GRACE_DAYS[reminder.level])
    subject = f"Subject: {LEVEL_TITLES[reminder.level]}: invoice {reminder.invoice_number}"
    due_now = reminder.open_amount + reminder.fee
    body = [
        f"Dear {customer_name},",
        "",
        f"Invoice {reminder.invoice_number} is {plural(reminder.days_overdue, 'day')} overdue.",
        f"Open amount: {format_amount(reminder.open_amount)}",
    ]
    if reminder.fee:
        body.append(f"Reminder fee: {format_amount(reminder.fee)}")
    body += ["", *wrap(LEVEL_MESSAGES[reminder.level]), "", f"Please pay {format_amount(due_now)} by {deadline.isoformat()}."]
    return "\n".join([subject, "", *body])


def render_renewal_notice(subscription: Subscription, renews_on: date) -> str:
    """Return the notice that tells a customer a subscription will bill soon.

    It names the plan, the day and what the renewal costs, with the tax of
    the customer.
    """
    totals = subscription.preview_renewal(renews_on)
    lines = [
        f"Your {subscription.plan.name} subscription renews on {renews_on.isoformat()}.",
        summary_row("Price before tax", totals.subtotal),
    ]
    if totals.discount_total:
        lines.append(summary_row("Discounts", -totals.discount_total))
    if totals.tax:
        lines.append(summary_row("Tax", totals.tax))
    lines.append(summary_row("Total", totals.total))
    return "\n".join(lines)


def render_reminder_letters(reminders: Iterable[Reminder], sent_on: date, separator: str = "\f") -> str:
    """Return the letters of many reminders as one text, each on a new page. No reminders give an empty text."""
    return separator.join(render_reminder_letter(reminder, sent_on) for reminder in reminders)
