from datetime import date
from decimal import Decimal

import pytest

from conftest import make_customer
from invoicing import (
    Address,
    BillingPeriod,
    Catalog,
    Coupon,
    CreditNote,
    Customer,
    CustomerRegistry,
    LineItem,
    PaymentError,
    Plan,
    PlanCatalog,
    Product,
    Refund,
    SubscriptionError,
    TaxCategory,
)
from ledger_helpers import ACME, ledger_with, make_invoice, make_payment

# Closing the books


def test_closed_books_refuse_documents_dated_in_the_closed_period():
    ledger = ledger_with(make_invoice("INV-1", "100.00"))
    ledger.close_period(date(2026, 3, 31))

    with pytest.raises(PaymentError, match="closed through 2026-03-31"):
        ledger.record_invoice(make_invoice("INV-2", issue_date=date(2026, 3, 31)))
    with pytest.raises(PaymentError, match="closed"):
        ledger.record_payment(make_payment("10.00", date(2026, 3, 20)))
    with pytest.raises(PaymentError, match="closed"):
        ledger.record_credit_note(CreditNote(ACME, "CN-1", [LineItem("Chair", Decimal("10.00"), 1)], invoice_number="INV-1", issue_date=date(2026, 3, 1)))
    with pytest.raises(PaymentError, match="closed"):
        ledger.record_refund(Refund("C-1", Decimal("1.00"), date(2026, 3, 1)))
    with pytest.raises(PaymentError, match="closed"):
        ledger.write_off("INV-1", date(2026, 3, 30), "Bad debt")


def test_documents_after_the_closed_period_are_accepted():
    ledger = ledger_with()
    ledger.close_period(date(2026, 3, 31))

    ledger.record_invoice(make_invoice("INV-2", issue_date=date(2026, 4, 1)))
    ledger.record_payment(make_payment("10.00", date(2026, 4, 5)))

    assert ledger.closed_through == date(2026, 3, 31)
    assert len(ledger.invoices()) == 1


def test_books_can_only_be_closed_further():
    ledger = ledger_with()
    ledger.close_period(date(2026, 3, 31))
    ledger.close_period(date(2026, 3, 31))
    ledger.close_period(date(2026, 6, 30))

    with pytest.raises(PaymentError, match="already"):
        ledger.close_period(date(2026, 5, 31))


def test_open_books_have_no_closing_day():
    assert ledger_with().closed_through is None


# Catalog rows


def test_catalog_is_built_from_rows_with_text_fields():
    rows = [
        {"sku": "nb-01", "name": "Notebook", "unit_price": "2.50", "weight_grams": "120", "cost_price": "1.00"},
        {"sku": "BK-01", "name": "Book", "unit_price": "1,020.00", "tax_category": "Reduced", "order_multiple": "6", "min_order_quantity": "12"},
    ]

    result = Catalog.from_rows(rows)

    assert result.errors == ()
    notebook = result.catalog.get("NB-01")
    assert (notebook.unit_price, notebook.weight_grams, notebook.cost_price) == (Decimal("2.50"), 120, Decimal("1.00"))
    book = result.catalog.get("BK-01")
    assert (book.unit_price, book.tax_category, book.order_multiple, book.min_order_quantity) == (Decimal("1020.00"), TaxCategory.REDUCED, 6, 12)


def test_bad_catalog_rows_are_reported_and_skipped():
    rows = [
        {"sku": "A-1", "name": "A", "unit_price": "1.00"},
        {"sku": "A-1", "name": "Again", "unit_price": "1.00"},
        {"sku": "B-1", "name": "B"},
        {"sku": "C-1", "name": "C", "unit_price": "cheap"},
        {"sku": "D-1", "name": "D", "unit_price": "1.00", "tax_category": "luxury"},
        {"sku": "E-1", "name": "E", "unit_price": "1.00", "weight_grams": "heavy"},
    ]

    result = Catalog.from_rows(rows)

    assert len(result.catalog) == 1
    assert [error.row for error in result.errors] == [2, 3, 4, 5, 6]
    assert "already" in result.errors[0].message and "unit_price is required" in result.errors[1].message
    assert "price" in result.errors[2].message and "luxury" in result.errors[3].message and "weight_grams" in result.errors[4].message


def test_catalog_rows_round_trip():
    catalog = Catalog(
        [
            Product("NB-01", "Notebook", Decimal("2.50"), weight_grams=120, cost_price=Decimal("1.00")),
            Product("BK-01", "Book", Decimal("20.00"), TaxCategory.REDUCED, "Hardcover", order_multiple=6, min_order_quantity=12),
            Product("PN-01", "Pen", Decimal("1.20")),
        ]
    )

    result = Catalog.from_rows(catalog.export_rows())

    assert result.errors == ()
    assert result.catalog.products == catalog.products


# Coupon text


@pytest.mark.parametrize(
    "text",
    [
        "SAVE10: 10% off",
        "SAVE10: 10% off from 50.00",
        "SAVE10: 10% off from 50.00, at most 20.00",
        "FIVE: 5.00 off until 2026-12-31",
        "BIG: 25% off from 100.00, at most 50.00 until 2026-12-31 starting 2026-01-01",
    ],
)
def test_describe_is_the_inverse_of_parse(text):
    assert Coupon.parse(text).describe() == text


def test_parse_reads_every_part():
    coupon = Coupon.parse("big: 25% off from 100.00, at most 50.00 until 2026-12-31 starting 2026-01-01")

    assert coupon == Coupon(
        "BIG", percent_off=Decimal("25"), minimum_subtotal=Decimal("100.00"), max_discount=Decimal("50.00"),
        expires_on=date(2026, 12, 31), starts_on=date(2026, 1, 1),
    )


@pytest.mark.parametrize("text", ["", "SAVE10", "SAVE10: ten percent off", "SAVE10: 10% off from", "SAVE10: 10% off until tomorrow", "SAVE10: 0% off"])
def test_parse_rejects_other_text(text):
    with pytest.raises(ValueError):
        Coupon.parse(text)


# Plan catalog

BASIC = Plan("BASIC", "Basic", Decimal("10.00"), extra_seat_price=Decimal("6.00"))
PRO = Plan("PRO", "Pro", Decimal("30.00"), included_seats=5, extra_seat_price=Decimal("4.00"))
TEAM = Plan("TEAM", "Team", Decimal("20.00"), extra_seat_price=Decimal("8.00"))
YEARLY = Plan("YR", "Yearly", Decimal("100.00"), BillingPeriod.YEARLY)


def test_plan_catalog_finds_plans_by_code():
    catalog = PlanCatalog([BASIC, PRO])

    assert catalog.get(" pro ") is PRO
    assert "basic" in catalog and len(catalog) == 2
    assert catalog.plans == (BASIC, PRO)
    with pytest.raises(SubscriptionError, match="no plan"):
        catalog.get("XX")
    with pytest.raises(SubscriptionError, match="already"):
        catalog.add(BASIC)


def test_plans_of_a_period_are_sorted_by_price():
    catalog = PlanCatalog([PRO, BASIC, YEARLY, TEAM])

    assert catalog.for_period(BillingPeriod.MONTHLY) == (BASIC, TEAM, PRO)
    assert catalog.for_period(BillingPeriod.YEARLY) == (YEARLY,)


def test_cheapest_plan_counts_the_extra_seats():
    catalog = PlanCatalog([BASIC, PRO, TEAM])

    assert catalog.cheapest_for(1) is BASIC
    assert catalog.cheapest_for(5) is PRO
    assert catalog.cheapest_for(1, BillingPeriod.YEARLY) is None


def test_upgrades_are_dearer_plans_with_the_same_period():
    catalog = PlanCatalog([BASIC, PRO, TEAM, YEARLY])

    assert catalog.upgrades_from(BASIC) == (TEAM, PRO)
    assert catalog.upgrades_from(PRO) == ()
    assert catalog.upgrades_from(YEARLY) == ()


# Registry duplicates


def test_find_duplicates_groups_customers_by_name_email_and_vat_id():
    registry = CustomerRegistry(
        [
            Customer("C-1", "Acme Ltd", Address("DE")),
            Customer("C-2", "ACME limited", Address("GB")),
            Customer("C-3", "Beta", Address("DE"), email="x@beta.example"),
            Customer("C-4", "Gamma", Address("DE"), email="x@beta.example"),
            Customer("C-5", "Delta", Address("DE"), vat_id="DE123456789"),
            Customer("C-6", "Delta Trading", Address("DE"), vat_id="DE123456789"),
            Customer("C-7", "Unique", Address("DE")),
        ]
    )

    groups = registry.find_duplicates()

    assert [[c.customer_id for c in group] for group in groups] == [["C-1", "C-2"], ["C-3", "C-4"], ["C-5", "C-6"]]


def test_no_duplicates_in_a_clean_registry():
    assert CustomerRegistry([make_customer("C-1", "Acme"), make_customer("C-2", "Beta")]).find_duplicates() == ()


def test_a_pair_that_shares_name_and_email_is_one_group():
    registry = CustomerRegistry(
        [Customer("C-1", "Acme", Address("DE"), email="a@acme.example"), Customer("C-2", "Acme GmbH", Address("DE"), email="a@acme.example")]
    )

    assert len(registry.find_duplicates()) == 1
