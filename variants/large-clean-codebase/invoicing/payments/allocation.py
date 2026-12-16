"""Allocation of a payment to open invoices."""

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from enum import Enum
from typing import TYPE_CHECKING

from invoicing.core.dates import add_months
from invoicing.core.money import ZERO, allocate_amount, split_amount
from invoicing.payments.balances import is_open

if TYPE_CHECKING:
    from invoicing.payments.payment import Payment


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
