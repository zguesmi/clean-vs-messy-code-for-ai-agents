from datetime import date
from decimal import Decimal

from invoicing import (
    Address,
    Customer,
    CustomerTier,
    Invoice,
    Ledger,
    LineItem,
    Payment,
    TaxCategory,
    aging_report,
    customer_statement,
    reminders_due,
)

# Both invoices are issued on 2 March and due on 1 April. On 20 April they are
# 19 days overdue. INV-1 has 0.99 left to pay, below 1.00, so it is no longer
# open. INV-2 has exactly 1.00 left, so it stays open.
ISSUED = date(2026, 3, 2)
PAID = date(2026, 3, 20)
ON = date(2026, 4, 20)


def _ledger():
    customer = Customer("C-1", "Acme Ltd", Address("DE"), CustomerTier.STANDARD)
    ledger = Ledger()
    for number in ("INV-1", "INV-2"):
        invoice = Invoice(customer, issue_date=ISSUED, number=number)
        invoice.add(LineItem("Service", Decimal("100.00"), 1, TaxCategory.ZERO))
        ledger.record_invoice(invoice)
    ledger.record_payment(Payment("C-1", Decimal("99.01"), PAID, invoice_number="INV-1"))
    ledger.record_payment(Payment("C-1", Decimal("99.00"), PAID, invoice_number="INV-2"))
    return ledger


def test_open_invoices_leave_out_small_leftovers():
    assert [invoice.number for invoice in _ledger().open_invoices(on=ON)] == ["INV-2"]


def test_aging_report_leaves_out_small_leftovers():
    report = aging_report(_ledger(), ON)

    assert [(row.customer_id, row.total) for row in report.rows] == [("C-1", Decimal("1.00"))]
    assert report.totals.total == Decimal("1.00")


def test_no_reminder_for_a_small_leftover():
    assert [(reminder.invoice_number, reminder.open_amount) for reminder in reminders_due(_ledger(), ON)] == [
        ("INV-2", Decimal("1.00"))
    ]


def test_statement_lists_no_small_leftover_as_open():
    statement = customer_statement(_ledger(), "C-1", date(2026, 3, 1), ON)

    assert [(item.invoice_number, item.open_amount) for item in statement.open_items] == [("INV-2", Decimal("1.00"))]
    # The leftover stays in the balance.
    assert statement.closing_balance == Decimal("1.99")
