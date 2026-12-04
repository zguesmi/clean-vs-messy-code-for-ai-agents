"""Allocation of a payment to open invoices."""

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from enum import Enum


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
    """

    OLDEST_FIRST = "oldest first"
    EARLIEST_DUE_FIRST = "earliest due first"
    LARGEST_FIRST = "largest first"
    SMALLEST_FIRST = "smallest first"


def order_candidates(candidates: Sequence[Candidate], strategy: AllocationStrategy) -> list[Candidate]:
    """Return the candidates in the order a strategy settles them. The input order breaks ties."""
    if strategy is AllocationStrategy.OLDEST_FIRST:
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
    return allocate_payment(amount, [(candidate.invoice_number, candidate.open_amount) for candidate in ordered])
