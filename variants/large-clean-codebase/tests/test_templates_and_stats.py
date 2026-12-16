from datetime import date
from decimal import Decimal

import pytest

from conftest import make_customer
from invoicing import (
    Address,
    Catalog,
    Customer,
    CustomerRegistry,
    DEFAULT_TAX_TABLE,
    Invoice,
    InvoiceError,
    InvoicingError,
    LineItem,
    Product,
    RecurringInvoice,
    TaxCategory,
    TaxRates,
    TaxTable,
)


def _template():
    invoice = Invoice(make_customer(tax_exempt=True), issue_date=date(2026, 1, 31), notes="Monthly fee")
    invoice.add(LineItem("Hosting", Decimal("50.00"), 1))
    return invoice


def test_due_invoices_are_made_for_every_missed_issue_day():
    schedule = RecurringInvoice(_template(), date(2026, 1, 31))

    invoices = schedule.issue_due_invoices(date(2026, 4, 1))

    assert [(i.number, i.issue_date) for i in invoices] == [
        ("REC-0001", date(2026, 1, 31)),
        ("REC-0002", date(2026, 2, 28)),
        ("REC-0003", date(2026, 3, 31)),
    ]
    assert all(i.total == Decimal("50.00") and i.notes == "Monthly fee" for i in invoices)
    assert schedule.issued == 3 and schedule.next_issue_day() == date(2026, 4, 30)


def test_nothing_is_made_twice_or_early():
    schedule = RecurringInvoice(_template(), date(2026, 1, 31), every_months=3, number_prefix="Q-")

    assert schedule.issue_due_invoices(date(2026, 1, 30)) == ()
    assert [i.number for i in schedule.issue_due_invoices(date(2026, 1, 31))] == ["Q-0001"]
    assert schedule.issue_due_invoices(date(2026, 4, 29)) == ()
    assert [i.issue_date for i in schedule.issue_due_invoices(date(2026, 8, 1))] == [date(2026, 4, 30), date(2026, 7, 31)]


def test_a_schedule_stops_at_its_last_day():
    schedule = RecurringInvoice(_template(), date(2026, 1, 31), until=date(2026, 2, 28))

    assert len(schedule.issue_due_invoices(date(2027, 1, 1))) == 2
    assert schedule.next_issue_day() is None


def test_bad_schedules_are_rejected():
    with pytest.raises(InvoiceError):
        RecurringInvoice(_template(), date(2026, 1, 31), every_months=0)
    with pytest.raises(InvoiceError):
        RecurringInvoice(_template(), date(2026, 1, 31), until=date(2026, 1, 30))


def test_issue_day_counts_from_the_first_issue_day():
    assert RecurringInvoice(_template(), date(2026, 1, 31)).issue_day(2) == date(2026, 3, 31)


def test_tax_tables_show_their_differences():
    base = TaxTable({"DE": TaxRates(Decimal("0.19"), Decimal("0.07")), "FR": TaxRates(Decimal("0.20"), Decimal("0.055"))})
    other = TaxTable({"DE": TaxRates(Decimal("0.16"), Decimal("0.07")), "NL": TaxRates(Decimal("0.21"), Decimal("0.09"))})

    assert base.differences_to(other) == {"DE": "changed", "FR": "removed", "NL": "added"}
    assert base.differences_to(base) == {}


def test_highest_standard_rate_and_zero_tax_jurisdictions():
    assert DEFAULT_TAX_TABLE.highest_standard_rate() == ("HU", Decimal("0.27"))
    assert TaxTable({}).highest_standard_rate() is None
    assert DEFAULT_TAX_TABLE.zero_tax_jurisdictions() == ("US-AK", "US-DE", "US-MT", "US-NH", "US-OR")


def test_anonymized_customer_keeps_what_the_accounts_need():
    customer = Customer("C-1", "Jane Doe", Address("DE", "by", "Hauptstr. 1", "Munich", "80331"), email="jane@example.org", vat_id="DE123456789", credit_limit=Decimal("500.00"))

    anonymous = customer.anonymized()

    assert (anonymous.customer_id, anonymous.name, anonymous.email) == ("C-1", "Former customer", "")
    assert anonymous.address == Address("DE", "BY")
    assert (anonymous.vat_id, anonymous.credit_limit) == ("DE123456789", Decimal("500.00"))


def test_customer_matches_text_in_id_name_email_and_vat_id():
    customer = Customer("C-1", "Acme Ltd", Address("DE"), email="Billing@acme.example", vat_id="DE123456789")

    assert all(customer.matches(text) for text in ("c-1", " ACME ", "billing@", "de1234"))
    assert not customer.matches("beta")


def test_registry_anonymize_and_filters():
    registry = CustomerRegistry(
        [
            Customer("C-1", "A", Address("DE"), email="a@a.example", credit_limit=Decimal("900.00")),
            Customer("C-2", "B", Address("DE"), credit_limit=Decimal("2000.00")),
            Customer("C-3", "C", Address("DE"), credit_limit=Decimal("100.00")),
        ]
    )

    assert [c.customer_id for c in registry.without_email()] == ["C-2", "C-3"]
    assert [c.customer_id for c in registry.with_credit_limit_above(Decimal("500.00"))] == ["C-2", "C-1"]
    assert registry.anonymize("C-1").name == "Former customer"
    assert registry.get("C-1").email == ""
    with pytest.raises(InvoicingError):
        registry.anonymize("C-9")


def test_catalog_statistics():
    catalog = Catalog(
        [
            Product("A-1", "A", Decimal("10.00"), cost_price=Decimal("9.00")),
            Product("B-1", "B", Decimal("30.00"), TaxCategory.REDUCED, cost_price=Decimal("10.00")),
            Product("C-1", "C", Decimal("5.00")),
            Product("D-1", "D", Decimal("100.00")),
        ]
    )
    catalog.discontinue("D-1")

    assert catalog.price_range() == (Decimal("5.00"), Decimal("30.00"))
    assert catalog.average_price() == Decimal("15.00")
    assert catalog.average_price(TaxCategory.REDUCED) == Decimal("30.00")
    assert catalog.average_price(TaxCategory.ZERO) is None
    assert catalog.category_counts() == {TaxCategory.STANDARD: 3, TaxCategory.REDUCED: 1, TaxCategory.ZERO: 0}
    assert [p.sku for p in catalog.missing_costs()] == ["C-1", "D-1"]
    assert [p.sku for p in catalog.low_margin(Decimal("50"))] == ["A-1"]
    assert Catalog().price_range() is None and Catalog().average_price() is None
