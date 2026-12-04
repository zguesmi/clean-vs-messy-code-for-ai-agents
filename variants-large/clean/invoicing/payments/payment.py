"""Payments: money received from a customer, and money paid back."""

from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal
from enum import Enum

from invoicing.core.money import HUNDRED, ZERO, round_to_cents, to_positive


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
