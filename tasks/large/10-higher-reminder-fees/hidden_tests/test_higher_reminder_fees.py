from datetime import date
from decimal import Decimal

from invoicing import Address, Customer, CustomerTier, Invoice, Ledger, LineItem, reminders_due

# Invoices are due 30 days after they are issued. On 1 May each invoice is at
# another dunning level: 5 days overdue is the first reminder, 20 days the
# second reminder and 30 days the final notice.
ON = date(2026, 5, 1)
ISSUED = {"INV-1": date(2026, 3, 27), "INV-2": date(2026, 3, 12), "INV-3": date(2026, 3, 2)}


def _reminders():
    customer = Customer("C-1", "Acme Ltd", Address("DE"), CustomerTier.STANDARD)
    ledger = Ledger()
    for number, issued in ISSUED.items():
        invoice = Invoice(customer, issue_date=issued, number=number)
        invoice.add(LineItem("Service", Decimal("100.00"), 1))
        ledger.record_invoice(invoice)
    return {reminder.invoice_number: reminder for reminder in reminders_due(ledger, ON)}


def test_first_reminder_stays_free():
    reminder = _reminders()["INV-1"]

    assert (reminder.level, reminder.fee) == (1, Decimal("0.00"))


def test_second_reminder_costs_7_50():
    reminder = _reminders()["INV-2"]

    assert (reminder.level, reminder.fee) == (2, Decimal("7.50"))


def test_final_notice_costs_15_00():
    reminder = _reminders()["INV-3"]

    assert (reminder.level, reminder.fee) == (3, Decimal("15.00"))
