from datetime import date
from decimal import Decimal

import pytest

from conftest import DAY
from invoicing import (
    AllocationStrategy,
    CreditNote,
    Ledger,
    LineItem,
    Payment,
    PaymentError,
    PaymentMethod,
    Refund,
    collections_candidates,
    reminder_schedule,
    reminders_due,
    total_fees,
)
from ledger_helpers import ACME, BETA, ledger_with, make_invoice, make_payment

PAID_ON = date(2026, 3, 20)


def _credit(number="CN-1", amount="30.00", invoice_number="", day=PAID_ON):
    return CreditNote(ACME, number, [LineItem("Chair", Decimal(amount), 1)], invoice_number=invoice_number, issue_date=day)


# Payment methods and processing fees


@pytest.mark.parametrize(
    "method, fee",
    [
        (PaymentMethod.BANK_TRANSFER, "0.00"),
        (PaymentMethod.CASH, "0.00"),
        (PaymentMethod.CARD, "3.20"),
        (PaymentMethod.DIRECT_DEBIT, "0.80"),
        (PaymentMethod.CHEQUE, "1.00"),
    ],
)
def test_processing_fee_follows_the_payment_method(method, fee):
    payment = Payment("C-1", Decimal("100.00"), PAID_ON, method=method)

    assert payment.processing_fee == Decimal(fee)
    assert payment.net_amount == Decimal("100.00") - Decimal(fee)


def test_payment_defaults_to_a_bank_transfer():
    assert Payment("C-1", Decimal("1.00"), PAID_ON).method is PaymentMethod.BANK_TRANSFER


# Allocation


def test_payment_settles_the_invoice_it_names_first():
    ledger = ledger_with(make_invoice("INV-1", "100.00"), make_invoice("INV-2", "100.00", issue_date=date(2026, 3, 5)))

    allocations = ledger.record_payment(Payment("C-1", Decimal("120.00"), PAID_ON, invoice_number="INV-2"))

    assert [(a.invoice_number, a.amount) for a in allocations] == [("INV-2", Decimal("100.00")), ("INV-1", Decimal("20.00"))]


def test_payment_naming_an_unknown_invoice_falls_back_to_the_order():
    ledger = ledger_with(make_invoice("INV-1", "100.00"))

    allocations = ledger.record_payment(Payment("C-1", Decimal("50.00"), PAID_ON, invoice_number="INV-9"))

    assert [a.invoice_number for a in allocations] == ["INV-1"]


@pytest.mark.parametrize(
    "strategy, first",
    [
        (AllocationStrategy.OLDEST_FIRST, "INV-A"),
        (AllocationStrategy.LARGEST_FIRST, "INV-C"),
        (AllocationStrategy.SMALLEST_FIRST, "INV-A"),
    ],
)
def test_strategy_orders_the_invoices_a_payment_settles(strategy, first):
    ledger = ledger_with(
        make_invoice("INV-A", "10.00", issue_date=date(2026, 3, 1)),
        make_invoice("INV-B", "50.00", issue_date=date(2026, 3, 2)),
        make_invoice("INV-C", "90.00", issue_date=date(2026, 3, 3)),
    )
    allocations = ledger.record_payment(make_payment("5.00"), strategy)

    assert allocations[0].invoice_number == first


def test_invoice_due_first_is_settled_first_by_that_strategy():
    from invoicing import Invoice, PaymentTerms

    short = Invoice(ACME, issue_date=date(2026, 3, 3), number="INV-S", terms=PaymentTerms(5))
    short.add(LineItem("Chair", Decimal("10.00"), 1))
    ledger = ledger_with(make_invoice("INV-1", "10.00", issue_date=date(2026, 3, 1)), short)

    allocations = ledger.record_payment(make_payment("4.00"), AllocationStrategy.EARLIEST_DUE_FIRST)

    assert allocations[0].invoice_number == "INV-S"


# Refunds and unapplied credit


def test_refund_pays_unapplied_credit_back():
    ledger = ledger_with(make_invoice("INV-1", "100.00"))
    ledger.record_payment(make_payment("130.00"))

    ledger.record_refund(Refund("C-1", Decimal("20.00"), PAID_ON))

    assert ledger.unapplied_credit("C-1") == Decimal("10.00")
    assert ledger.balance("C-1") == Decimal("-10.00")


def test_refund_above_the_unapplied_credit_is_refused():
    ledger = ledger_with(make_invoice("INV-1", "100.00"))
    ledger.record_payment(make_payment("110.00"))

    with pytest.raises(PaymentError, match="more than"):
        ledger.record_refund(Refund("C-1", Decimal("10.01"), PAID_ON))


def test_refund_of_everything_leaves_a_zero_balance():
    ledger = ledger_with(make_invoice("INV-1", "100.00"))
    ledger.record_payment(make_payment("150.00"))

    ledger.record_refund(Refund("C-1", Decimal("50.00"), PAID_ON))

    assert ledger.balance("C-1") == Decimal("0.00")
    assert ledger.refunds() == (Refund("C-1", Decimal("50.00"), PAID_ON),)


def test_balance_on_a_day_leaves_later_refunds_out():
    ledger = ledger_with(make_invoice("INV-1", "100.00"))
    ledger.record_payment(make_payment("150.00"))
    ledger.record_refund(Refund("C-1", Decimal("50.00"), date(2026, 4, 1)))

    assert ledger.balance("C-1", PAID_ON) == Decimal("-50.00")


def test_apply_credit_settles_open_invoices_with_unapplied_money():
    ledger = ledger_with(make_invoice("INV-1", "100.00"))
    ledger.record_payment(make_payment("100.00"))
    ledger.record_invoice(make_invoice("INV-2", "40.00", issue_date=date(2026, 4, 1)))
    ledger.record_credit_note(_credit(amount="25.00", day=date(2026, 4, 2)))

    allocations = ledger.apply_credit("C-1", date(2026, 4, 3))

    assert [(a.invoice_number, a.amount) for a in allocations] == [("INV-2", Decimal("25.00"))]
    assert ledger.open_amount("INV-2") == Decimal("15.00")
    assert ledger.unapplied_credit("C-1") == Decimal("0.00")


def test_apply_credit_without_credit_does_nothing():
    assert ledger_with(make_invoice()).apply_credit("C-1", PAID_ON) == ()


# Write-offs


def test_write_off_closes_the_open_amount():
    ledger = ledger_with(make_invoice("INV-1", "100.00"))
    ledger.record_payment(make_payment("97.00"))

    write_off = ledger.write_off("INV-1", date(2026, 4, 1), " Not worth chasing ")

    assert (write_off.amount, write_off.reason) == (Decimal("3.00"), "Not worth chasing")
    assert ledger.open_amount("INV-1") == Decimal("0.00")
    assert ledger.open_invoices() == ()
    assert ledger.balance("C-1") == Decimal("0.00")
    assert ledger.write_offs() == (write_off,)


def test_write_off_does_not_create_unapplied_credit():
    ledger = ledger_with(make_invoice("INV-1", "100.00"))
    ledger.write_off("INV-1", PAID_ON, "Bad debt")

    assert ledger.unapplied_credit("C-1") == Decimal("0.00")


def test_write_off_needs_something_open_and_a_reason():
    ledger = ledger_with(make_invoice("INV-1", "100.00"))
    ledger.record_payment(make_payment("100.00"))

    with pytest.raises(PaymentError, match="nothing open"):
        ledger.write_off("INV-1", PAID_ON, "Bad debt")
    with pytest.raises(PaymentError, match="reason"):
        ledger_with(make_invoice()).write_off("INV-1", PAID_ON, " ")


# Disputes and reminders


def test_disputed_invoice_gets_no_reminder():
    ledger = ledger_with(make_invoice("INV-1", "100.00"), make_invoice("INV-2", "50.00"))
    ledger.dispute("INV-1", date(2026, 4, 2), "Goods damaged")

    reminders = reminders_due(ledger, date(2026, 4, 20))

    assert [r.invoice_number for r in reminders] == ["INV-2"]
    assert ledger.is_disputed("INV-1")
    assert ledger.dispute_reason("INV-1") == "Goods damaged"


def test_resolved_dispute_gets_reminders_again():
    ledger = ledger_with(make_invoice("INV-1", "100.00"))
    ledger.dispute("INV-1", date(2026, 4, 2), "Goods damaged")
    ledger.resolve_dispute("INV-1", date(2026, 4, 10))

    assert len(reminders_due(ledger, date(2026, 4, 20))) == 1
    assert ledger.dispute_reason("INV-1") == ""


def test_dispute_errors():
    ledger = ledger_with(make_invoice("INV-1", "100.00"))
    ledger.dispute("INV-1", PAID_ON, "Why")

    with pytest.raises(PaymentError, match="already"):
        ledger.dispute("INV-1", PAID_ON, "Again")
    with pytest.raises(PaymentError, match="reason"):
        ledger_with(make_invoice()).dispute("INV-1", PAID_ON, "")
    with pytest.raises(PaymentError, match="not disputed"):
        ledger_with(make_invoice()).resolve_dispute("INV-1", PAID_ON)


def test_skip_sent_leaves_out_levels_that_went_out():
    ledger = ledger_with(make_invoice("INV-1", "100.00"))
    ledger.record_reminder_sent("INV-1", 1, date(2026, 4, 3))

    assert reminders_due(ledger, date(2026, 4, 5), skip_sent=True) == ()
    assert len(reminders_due(ledger, date(2026, 4, 5))) == 1
    (reminder,) = reminders_due(ledger, date(2026, 4, 20), skip_sent=True)
    assert reminder.level == 2


def test_last_reminder_level_is_zero_before_any_reminder():
    assert ledger_with(make_invoice()).last_reminder_level("INV-1") == 0


def test_reminder_schedule_lists_the_start_of_each_level():
    invoice = make_invoice("INV-1")

    assert reminder_schedule(invoice) == ((1, date(2026, 4, 2)), (2, date(2026, 4, 16)), (3, date(2026, 5, 1)))


def test_total_fees_adds_the_fees_of_reminders():
    ledger = ledger_with(make_invoice("INV-1", "100.00"), make_invoice("INV-2", "50.00"))

    reminders = reminders_due(ledger, date(2026, 4, 20))
    assert total_fees(reminders) == sum(reminder.fee for reminder in reminders)
    assert len(reminders) == 2
    assert total_fees(()) == Decimal("0.00")


def test_collections_candidates_need_age_amount_and_no_dispute():
    ledger = ledger_with(
        make_invoice("INV-1", "100.00"),
        make_invoice("INV-2", "40.00"),
        make_invoice("INV-3", "100.00"),
        make_invoice("INV-4", "100.00", issue_date=date(2026, 3, 20)),
    )
    ledger.dispute("INV-3", date(2026, 4, 2), "Disputed")

    found = collections_candidates(ledger, date(2026, 6, 15))

    assert [invoice.number for invoice in found] == ["INV-1"]


def test_collections_candidates_take_custom_limits():
    ledger = ledger_with(make_invoice("INV-2", "40.00"))

    found = collections_candidates(ledger, date(2026, 4, 20), minimum_days=10, minimum_amount=Decimal("10.00"))

    assert len(found) == 1


# Standing, days to pay and audit trail


def test_standing_follows_the_open_amount():
    ledger = ledger_with(make_invoice("INV-1", "100.00"))

    assert ledger.standing("INV-1") == "unpaid"
    ledger.record_payment(make_payment("40.00"))
    assert ledger.standing("INV-1") == "partly paid"
    assert ledger.standing("INV-1", date(2026, 3, 10)) == "unpaid"
    ledger.record_payment(make_payment("60.00"))
    assert ledger.standing("INV-1") == "paid"


def test_days_to_pay_counts_from_issue_to_the_last_payment():
    ledger = ledger_with(make_invoice("INV-1", "100.00"))
    ledger.record_payment(make_payment("40.00", date(2026, 3, 10)))
    ledger.record_payment(make_payment("60.00", date(2026, 3, 22)))

    assert ledger.paid_on("INV-1") == date(2026, 3, 22)
    assert ledger.days_to_pay("INV-1") == 20


def test_days_to_pay_is_none_while_the_invoice_is_open():
    ledger = ledger_with(make_invoice("INV-1", "100.00"))

    assert ledger.days_to_pay("INV-1") is None
    assert ledger.paid_on("INV-1") is None


def test_average_days_to_pay_covers_settled_invoices_only():
    ledger = ledger_with(
        make_invoice("INV-1", "10.00", issue_date=date(2026, 3, 1)),
        make_invoice("INV-2", "10.00", issue_date=date(2026, 3, 1)),
        make_invoice("INV-3", "10.00", issue_date=date(2026, 3, 1)),
    )
    ledger.record_payment(make_payment("10.00", date(2026, 3, 11)))
    ledger.record_payment(make_payment("10.00", date(2026, 3, 22)))

    assert ledger.average_days_to_pay("C-1") == Decimal("15.5")


def test_average_days_to_pay_is_none_without_settled_invoices():
    assert ledger_with(make_invoice()).average_days_to_pay("C-1") is None


def test_audit_trail_lists_everything_in_the_order_recorded():
    ledger = ledger_with(make_invoice("INV-1", "100.00"), make_invoice("INV-2", "10.00", BETA))
    ledger.record_payment(Payment("C-1", Decimal("30.00"), PAID_ON, reference="BANK-1"))
    ledger.record_reminder_sent("INV-1", 1, date(2026, 4, 3))

    assert [(e.kind, e.reference, e.customer_id, e.amount) for e in ledger.events()] == [
        ("invoice", "INV-1", "C-1", Decimal("100.00")),
        ("invoice", "INV-2", "C-2", Decimal("10.00")),
        ("payment", "BANK-1", "C-1", Decimal("30.00")),
        ("reminder", "INV-1", "C-1", Decimal("0.00")),
    ]
    assert [e.kind for e in ledger.events("C-2")] == ["invoice"]


def test_audit_events_carry_the_day_they_happened():
    ledger = ledger_with(make_invoice("INV-1", "100.00"))
    ledger.write_off("INV-1", date(2026, 5, 1), "Bad debt")

    assert [e.day for e in ledger.events()] == [DAY, date(2026, 5, 1)]


def test_payments_between_lists_payments_of_a_period():
    from invoicing import month_period

    ledger = ledger_with(make_invoice("INV-1", "100.00"))
    ledger.record_payment(make_payment("10.00", date(2026, 3, 31)))
    ledger.record_payment(make_payment("20.00", date(2026, 4, 1)))

    assert [p.amount for p in ledger.payments_between(month_period(2026, 3))] == [Decimal("10.00")]
