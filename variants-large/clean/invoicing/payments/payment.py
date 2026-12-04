"""Payments: money received from a customer, and money paid back."""

from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal
from enum import Enum

from invoicing.core.money import HUNDRED, ZERO, parse_amount, round_to_cents, to_positive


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
