"""Allocation of a payment to open invoices, oldest first."""

from collections.abc import Sequence
from dataclasses import dataclass
from decimal import Decimal


@dataclass(frozen=True)
class Allocation:
    """Part of a payment that was applied to one invoice."""

    invoice_number: str
    amount: Decimal


def allocate_payment(amount: Decimal, open_amounts: Sequence[tuple[str, Decimal]]) -> tuple[Allocation, ...]:
    """Spread a payment over invoices in the order given.

    Each invoice gets what it still has to pay, or what is left of the
    payment, whichever is less. Invoices with nothing to pay get no
    allocation. What is left after the last invoice is not allocated.

    Args:
        amount: The amount to spread.
        open_amounts: Invoice number and open amount, oldest invoice first.
    """
    remaining = amount
    allocations = []
    for invoice_number, open_amount in open_amounts:
        portion = min(remaining, open_amount)
        if portion:
            allocations.append(Allocation(invoice_number, portion))
            remaining -= portion
    return tuple(allocations)

