from datetime import date
from decimal import Decimal

import pytest

from conftest import DAY, make_customer
from invoicing import (
    Allocation,
    CreditNote,
    Invoice,
    InvoicingError,
    LineItem,
    Ledger,
    Payment,
    PaymentError,
    credit_invoice,
)
from ledger_helpers import ACME, BETA, ledger_with, make_invoice, make_payment

PAY_DAY = date(2026, 3, 20)


# Payment


def test_payment_keeps_its_fields():
    payment = Payment(" C-1 ", Decimal("12.50"), PAY_DAY, reference=" BANK-77 ")

    assert payment.customer_id == "C-1"
    assert payment.amount == Decimal("12.50")
    assert payment.received_on == PAY_DAY
    assert payment.reference == "BANK-77"


def test_payment_reference_defaults_to_empty():
    assert Payment("C-1", Decimal("1"), PAY_DAY).reference == ""


def test_payment_accepts_an_int_amount():
    assert Payment("C-1", 5, PAY_DAY).amount == Decimal("5")


@pytest.mark.parametrize("amount", [Decimal("0"), Decimal("-5.00")])
def test_payment_rejects_an_amount_that_is_not_positive(amount):
    with pytest.raises(ValueError):
        Payment("C-1", amount, PAY_DAY)


def test_payment_rejects_a_float_amount():
    with pytest.raises(TypeError):
        Payment("C-1", 5.5, PAY_DAY)


def test_payment_rejects_an_empty_customer_id():
    with pytest.raises(ValueError):
        Payment("  ", Decimal("5"), PAY_DAY)


def test_payment_error_is_an_invoicing_error():
    assert issubclass(PaymentError, InvoicingError)


def test_allocation_keeps_its_fields():
    allocation = Allocation("INV-1", Decimal("10.00"))

    assert (allocation.invoice_number, allocation.amount) == ("INV-1", Decimal("10.00"))


# Recording invoices


def test_new_ledger_is_empty():
    ledger = Ledger()

    assert ledger.invoices() == ()
    assert ledger.open_invoices() == ()
    assert ledger.customer_ids() == ()
    assert ledger.balance("C-1") == Decimal("0.00")
    assert ledger.unapplied_credit("C-1") == Decimal("0.00")


def test_recorded_invoice_is_open_for_its_full_total():
    invoice = make_invoice()
    ledger = ledger_with(invoice)

    assert ledger.open_amount("INV-1") == Decimal("100.00")
    assert ledger.open_invoices() == (invoice,)
    assert ledger.invoice("INV-1") is invoice


def test_ledger_rejects_an_invoice_without_a_customer():
    invoice = Invoice(issue_date=DAY, number="INV-1")

    with pytest.raises(PaymentError, match="customer"):
        Ledger().record_invoice(invoice)


def test_ledger_rejects_an_invoice_without_a_number():
    with pytest.raises(PaymentError, match="number"):
        Ledger().record_invoice(make_invoice(number=""))


def test_ledger_rejects_a_number_it_has_seen():
    ledger = ledger_with(make_invoice())

    with pytest.raises(PaymentError, match="INV-1 already"):
        ledger.record_invoice(make_invoice(amount="5.00"))


def test_open_amount_of_an_unknown_invoice_fails():
    with pytest.raises(PaymentError, match="no invoice INV-9"):
        Ledger().open_amount("INV-9")


def test_ledger_lists_invoices_oldest_issue_date_first():
    late = make_invoice("INV-2", issue_date=date(2026, 4, 1))
    early = make_invoice("INV-1", issue_date=date(2026, 3, 1))

    assert ledger_with(late, early).invoices() == (early, late)


def test_ledger_lists_invoices_of_one_customer():
    acme = make_invoice("INV-1")
    beta = make_invoice("INV-2", customer=BETA)
    ledger = ledger_with(acme, beta)

    assert ledger.invoices("C-2") == (beta,)
    assert ledger.open_invoices("C-1") == (acme,)


def test_ledger_lists_invoices_issued_up_to_a_day():
    march = make_invoice("INV-1", issue_date=date(2026, 3, 1))
    april = make_invoice("INV-2", issue_date=date(2026, 4, 1))
    ledger = ledger_with(march, april)

    assert ledger.invoices(on=date(2026, 3, 31)) == (march,)
    assert ledger.invoices(on=date(2026, 4, 1)) == (march, april)
    assert ledger.open_invoices(on=date(2026, 3, 31)) == (march,)


def test_customer_ids_are_sorted_and_unique():
    ledger = ledger_with(make_invoice("INV-1", customer=BETA), make_invoice("INV-2"), make_invoice("INV-3"))

    assert ledger.customer_ids() == ("C-1", "C-2")


# Payments


def test_payment_that_covers_an_invoice_closes_it():
    ledger = ledger_with(make_invoice())

    allocations = ledger.record_payment(make_payment("100.00"))

    assert allocations == (Allocation("INV-1", Decimal("100.00")),)
    assert ledger.open_amount("INV-1") == Decimal("0.00")
    assert ledger.open_invoices() == ()
    assert ledger.balance("C-1") == Decimal("0.00")


def test_part_payment_leaves_the_rest_open():
    ledger = ledger_with(make_invoice())

    allocations = ledger.record_payment(make_payment("40.00"))

    assert allocations == (Allocation("INV-1", Decimal("40.00")),)
    assert ledger.open_amount("INV-1") == Decimal("60.00")
    assert len(ledger.open_invoices()) == 1
    assert ledger.balance("C-1") == Decimal("60.00")


def test_two_part_payments_add_up():
    ledger = ledger_with(make_invoice())

    ledger.record_payment(make_payment("40.00"))
    ledger.record_payment(make_payment("35.00"))

    assert ledger.open_amount("INV-1") == Decimal("25.00")


def test_payment_goes_to_the_oldest_invoice_first():
    ledger = ledger_with(
        make_invoice("INV-2", "50.00", issue_date=date(2026, 3, 10)),
        make_invoice("INV-1", "100.00", issue_date=date(2026, 3, 2)),
    )

    allocations = ledger.record_payment(make_payment("120.00"))

    assert allocations == (Allocation("INV-1", Decimal("100.00")), Allocation("INV-2", Decimal("20.00")))
    assert ledger.open_amount("INV-2") == Decimal("30.00")


def test_payment_skips_invoices_that_are_paid():
    ledger = ledger_with(make_invoice("INV-1", "100.00"), make_invoice("INV-2", "50.00", issue_date=date(2026, 3, 10)))
    ledger.record_payment(make_payment("100.00"))

    allocations = ledger.record_payment(make_payment("50.00", date(2026, 3, 25)))

    assert allocations == (Allocation("INV-2", Decimal("50.00")),)


def test_payment_above_the_open_amounts_leaves_unapplied_credit():
    ledger = ledger_with(make_invoice())

    allocations = ledger.record_payment(make_payment("130.00"))

    assert allocations == (Allocation("INV-1", Decimal("100.00")),)
    assert ledger.unapplied_credit("C-1") == Decimal("30.00")
    assert ledger.balance("C-1") == Decimal("-30.00")


def test_payment_without_invoices_is_unapplied_credit():
    ledger = Ledger()

    allocations = ledger.record_payment(make_payment("25.00"))

    assert allocations == ()
    assert ledger.unapplied_credit("C-1") == Decimal("25.00")
    assert ledger.balance("C-1") == Decimal("-25.00")


def test_payment_ignores_invoices_issued_after_it_arrived():
    ledger = ledger_with(
        make_invoice("INV-1", "100.00", issue_date=date(2026, 3, 2)),
        make_invoice("INV-2", "100.00", issue_date=date(2026, 4, 2)),
    )

    allocations = ledger.record_payment(make_payment("150.00", date(2026, 3, 20)))

    assert allocations == (Allocation("INV-1", Decimal("100.00")),)
    assert ledger.open_amount("INV-2") == Decimal("100.00")


def test_payment_goes_only_to_invoices_of_its_customer():
    ledger = ledger_with(make_invoice("INV-1", "100.00", customer=BETA))

    allocations = ledger.record_payment(make_payment("100.00", customer=ACME))

    assert allocations == ()
    assert ledger.open_amount("INV-1") == Decimal("100.00")


def test_ledger_lists_payments_by_customer():
    first, second = make_payment("10.00"), make_payment("20.00", customer=BETA)
    ledger = Ledger()
    ledger.record_payment(first)
    ledger.record_payment(second)

    assert ledger.payments() == (first, second)
    assert ledger.payments("C-2") == (second,)


# Credit notes


def _credit_note(invoice, lines=None):
    return credit_invoice(invoice, lines, issue_date=date(2026, 3, 15))


def test_credit_note_lowers_the_open_amount_of_its_invoice():
    invoice = make_invoice()
    ledger = ledger_with(invoice)

    ledger.record_credit_note(_credit_note(invoice, [LineItem("Chair", Decimal("100.00"), 1, sku="CH-01")]))

    assert ledger.open_amount("INV-1") == Decimal("0.00")
    assert ledger.open_invoices() == ()
    assert ledger.balance("C-1") == Decimal("0.00")


def test_partial_credit_note_leaves_the_rest_open():
    invoice = Invoice(ACME, issue_date=DAY, number="INV-1")
    invoice.add(LineItem("Chair", Decimal("40.00"), 3, sku="CH-01"))
    ledger = ledger_with(invoice)

    note = _credit_note(invoice, [LineItem("Chair", Decimal("40.00"), 1, sku="CH-01")])
    ledger.record_credit_note(note)

    assert ledger.open_amount("INV-1") == Decimal("80.00")
    assert ledger.credit_notes() == (note,)
    assert ledger.credit_notes("C-2") == ()


def test_credit_note_for_a_paid_invoice_is_unapplied_credit():
    invoice = make_invoice()
    ledger = ledger_with(invoice)
    ledger.record_payment(make_payment("100.00"))

    ledger.record_credit_note(_credit_note(invoice))

    assert ledger.open_amount("INV-1") == Decimal("0.00")
    assert ledger.unapplied_credit("C-1") == Decimal("100.00")
    assert ledger.balance("C-1") == Decimal("-100.00")


def test_credit_note_without_invoice_is_unapplied_credit():
    ledger = ledger_with(make_invoice())
    note = CreditNote(ACME, "CN-9", [LineItem("Service", Decimal("30.00"), 1)], issue_date=PAY_DAY)

    ledger.record_credit_note(note)

    assert ledger.open_amount("INV-1") == Decimal("100.00")
    assert ledger.unapplied_credit("C-1") == Decimal("30.00")
    assert ledger.balance("C-1") == Decimal("70.00")


def test_credit_note_for_an_unknown_invoice_fails():
    other = make_invoice("INV-9")

    with pytest.raises(PaymentError, match="no invoice INV-9"):
        Ledger().record_credit_note(_credit_note(other))


def test_credit_note_of_another_customer_fails():
    invoice = make_invoice(customer=ACME)
    ledger = ledger_with(invoice)
    foreign = make_invoice("INV-1", customer=BETA)

    with pytest.raises(PaymentError, match="another customer"):
        ledger.record_credit_note(_credit_note(foreign))


def test_ledger_rejects_a_credit_note_number_it_has_seen():
    invoice = make_invoice()
    ledger = ledger_with(invoice)
    note = _credit_note(invoice, [LineItem("Chair", Decimal("100.00"), 1, sku="CH-01")])
    ledger.record_credit_note(note)

    with pytest.raises(PaymentError, match="already"):
        ledger.record_credit_note(note)


def test_ledger_rejects_a_credit_note_without_a_customer():
    note = CreditNote(None, "CN-1", [LineItem("Service", Decimal("30.00"), 1)])

    with pytest.raises(PaymentError, match="customer"):
        Ledger().record_credit_note(note)


def test_ledger_rejects_a_credit_note_without_a_number():
    note = CreditNote(ACME, "", [LineItem("Service", Decimal("30.00"), 1)])

    with pytest.raises(PaymentError, match="number"):
        Ledger().record_credit_note(note)


# Dated views


def test_open_amount_on_a_day_counts_only_payments_up_to_that_day():
    ledger = ledger_with(make_invoice())
    ledger.record_payment(make_payment("40.00", date(2026, 3, 20)))

    assert ledger.open_amount("INV-1", date(2026, 3, 19)) == Decimal("100.00")
    assert ledger.open_amount("INV-1", date(2026, 3, 20)) == Decimal("60.00")


def test_invoice_is_open_on_a_day_before_it_was_paid():
    ledger = ledger_with(make_invoice())
    ledger.record_payment(make_payment("100.00", date(2026, 3, 20)))

    assert len(ledger.open_invoices(on=date(2026, 3, 19))) == 1
    assert ledger.open_invoices(on=date(2026, 3, 20)) == ()


def test_balance_on_a_day_counts_documents_up_to_that_day():
    ledger = ledger_with(make_invoice("INV-1", "100.00", issue_date=date(2026, 3, 2)))
    ledger.record_invoice(make_invoice("INV-2", "50.00", issue_date=date(2026, 3, 25)))
    ledger.record_payment(make_payment("30.00", date(2026, 3, 20)))

    assert ledger.balance("C-1", date(2026, 3, 1)) == Decimal("0.00")
    assert ledger.balance("C-1", date(2026, 3, 19)) == Decimal("100.00")
    assert ledger.balance("C-1", date(2026, 3, 20)) == Decimal("70.00")
    assert ledger.balance("C-1", date(2026, 3, 25)) == Decimal("120.00")
    assert ledger.balance("C-1") == Decimal("120.00")


def test_balance_of_one_customer_ignores_the_others():
    ledger = ledger_with(make_invoice("INV-1", "100.00"), make_invoice("INV-2", "70.00", customer=BETA))

    assert ledger.balance("C-1") == Decimal("100.00")
    assert ledger.balance("C-2") == Decimal("70.00")


def test_taxed_invoice_is_open_for_its_total_with_tax():
    invoice = Invoice(make_customer("C-3", "Gamma"), issue_date=DAY, number="INV-3")
    invoice.add(LineItem("Chair", Decimal("100.00"), 1))
    ledger = ledger_with(invoice)

    assert ledger.open_amount("INV-3") == Decimal("119.00")
