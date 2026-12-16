"""Builders for ledger, report and rendering tests. They use the public API only."""

from datetime import date
from decimal import Decimal

from conftest import DAY, make_customer
from invoicing import Invoice, LineItem, Ledger, Payment

ACME = make_customer("C-1", "Acme Ltd", tax_exempt=True)
BETA = make_customer("C-2", "Beta GmbH", tax_exempt=True)


def make_invoice(number="INV-1", amount="100.00", customer=ACME, issue_date=DAY) -> Invoice:
    """An invoice with one line for the whole amount. Tax exempt customers pay the amount as is."""
    invoice = Invoice(customer, issue_date=issue_date, number=number)
    invoice.add(LineItem("Chair", Decimal(amount), 1, sku="CH-01"))
    return invoice


def make_payment(amount="100.00", day=date(2026, 3, 20), customer=ACME) -> Payment:
    return Payment(customer.customer_id, Decimal(amount), day)


def ledger_with(*invoices: Invoice) -> Ledger:
    ledger = Ledger()
    for invoice in invoices:
        ledger.record_invoice(invoice)
    return ledger
