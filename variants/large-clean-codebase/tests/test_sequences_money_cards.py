from decimal import Decimal

import pytest

from conftest import make_customer
from invoicing import (
    Address,
    Customer,
    CustomerTier,
    YearlySequence,
    format_money,
    generate_coupons,
    render_customer_card,
)


def test_yearly_sequence_restarts_every_year():
    sequence = YearlySequence("INV-", width=3)

    assert [sequence.next_number(2026), sequence.next_number(2026), sequence.next_number(2027), sequence.next_number(2026)] == [
        "INV-2026-001", "INV-2026-002", "INV-2027-001", "INV-2026-003",
    ]
    assert (sequence.issued(2026), sequence.issued(2027), sequence.issued(2020)) == (3, 1, 0)
    assert sequence.years() == (2026, 2027)


@pytest.mark.parametrize(
    "currency, language, text",
    [("EUR", "en", "€1,234.50"), ("EUR", "de", "1.234,50 €"), ("usd", "en", "$1,234.50"), ("GBP", "fr", "1 234,50 £"), ("CHF", "ch", "1’234.50 CHF")],
)
def test_format_money(currency, language, text):
    assert format_money(Decimal("1234.5"), currency, language) == text


def test_format_money_defaults_to_euros_in_english_and_rejects_unknown_currencies():
    assert format_money(Decimal("5")) == "€5.00"
    with pytest.raises(ValueError, match="unknown currency"):
        format_money(Decimal("5"), "XYZ")
    with pytest.raises(ValueError, match="unknown language"):
        format_money(Decimal("5"), "EUR", "xx")


def test_generated_coupons_share_their_terms_and_have_numbered_codes():
    coupons = generate_coupons("SPRING-", 3, start=8, width=3, percent_off=Decimal("10"), minimum_subtotal=Decimal("20.00"))

    assert [coupon.code for coupon in coupons] == ["SPRING-008", "SPRING-009", "SPRING-010"]
    assert all(coupon.percent_off == Decimal("10") and coupon.minimum_subtotal == Decimal("20.00") for coupon in coupons)


@pytest.mark.parametrize("arguments", [{"count": 0}, {"count": 2, "start": 0}])
def test_bad_batches_are_rejected(arguments):
    with pytest.raises(ValueError):
        generate_coupons("X-", percent_off=Decimal("5"), **arguments)


def test_customer_card():
    customer = Customer(
        "C-1", "Acme Ltd", Address("DE", street="Hauptstr. 1", city="Berlin", postal_code="10115"), CustomerTier.GOLD,
        credit_limit=Decimal("2500.00"), email="a@acme.example", vat_id="DE123456789",
    )

    assert render_customer_card(customer).splitlines() == [
        "Acme Ltd (C-1)",
        "",
        "Hauptstr. 1",
        "10115 Berlin",
        "DE",
        "",
        "Email: a@acme.example",
        "VAT ID: DE123456789",
        "",
        "Tier: gold (10% discount, 60 days to pay, credit limit 20000.00)",
        "Credit limit: 2,500.00 (own limit)",
    ]


def test_customer_card_without_contact_data_and_with_tier_limit():
    card = render_customer_card(make_customer(tax_exempt=True))

    assert "Email" not in card and "VAT ID" not in card and "Tax exempt" in card
    assert card.splitlines()[-1] == "Credit limit: 1,000.00"
