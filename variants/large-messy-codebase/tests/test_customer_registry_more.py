from decimal import Decimal

import pytest

from conftest import make_customer
from invoicing import CustomerRegistry, CustomerTier, InvoicingError

ACME = make_customer("C-1", "Acme Ltd", tier=CustomerTier.GOLD)
BETA = make_customer("C-2", "Beta GmbH", country="DE", tier=CustomerTier.SILVER)
CAFE = make_customer("C-3", "Cafe Bleu", country="FR")
DELTA = make_customer("C-4", "Delta Inc", country="US", region="CA", tier=CustomerTier.GOLD)


@pytest.fixture
def registry():
    return CustomerRegistry([ACME, BETA, CAFE, DELTA])


def test_remove_takes_a_customer_out(registry):
    registry.remove("C-2")

    assert "C-2" not in registry
    assert len(registry) == 3


def test_remove_unknown_customer_is_an_error(registry):
    with pytest.raises(InvoicingError):
        registry.remove("C-9")


def test_replace_swaps_the_customer_with_the_same_id(registry):
    registry.replace(BETA.with_tier(CustomerTier.GOLD))

    assert registry.get("C-2").tier is CustomerTier.GOLD
    assert [customer.customer_id for customer in registry] == ["C-1", "C-2", "C-3", "C-4"]


def test_replace_unknown_customer_is_an_error(registry):
    with pytest.raises(InvoicingError):
        registry.replace(make_customer("C-9", "Nobody"))


def test_search_without_filters_returns_everyone(registry):
    assert len(registry.search()) == 4


def test_search_by_tier(registry):
    assert [c.customer_id for c in registry.search(tier=CustomerTier.GOLD)] == ["C-1", "C-4"]


def test_search_by_country(registry):
    assert [c.customer_id for c in registry.search(country="de")] == ["C-1", "C-2"]


def test_search_by_name_ignores_case(registry):
    assert [c.customer_id for c in registry.search(name="LTD")] == ["C-1"]


def test_search_combines_filters(registry):
    found = registry.search(country="DE", tier=CustomerTier.SILVER, name="beta")

    assert [c.customer_id for c in found] == ["C-2"]


def test_search_with_no_match_is_empty(registry):
    assert registry.search(country="NL") == ()


def test_tier_counts_list_every_tier(registry):
    assert registry.tier_counts() == {
        CustomerTier.STANDARD: 1,
        CustomerTier.SILVER: 1,
        CustomerTier.GOLD: 2,
    }


def test_customer_ids_are_sorted(registry):
    registry.add(make_customer("A-1", "Alpha"))

    assert registry.customer_ids() == ("A-1", "C-1", "C-2", "C-3", "C-4")


def test_from_rows_builds_customers_from_text_fields():
    rows = [
        {"customer_id": "C-1", "name": "Acme Ltd", "country": "de", "tier": "gold", "credit_limit": "2,500.00"},
        {"customer_id": "C-2", "name": "Beta", "country": "US", "region": "ca", "tax_exempt": "yes", "email": "b@beta.example"},
    ]

    result = CustomerRegistry.from_rows(rows)

    assert result.errors == ()
    first = result.registry.get("C-1")
    assert (first.tier, first.credit_limit, first.address.country) == (CustomerTier.GOLD, Decimal("2500.00"), "DE")
    second = result.registry.get("C-2")
    assert (second.tax_exempt, second.address.code, second.email) == (True, "US-CA", "b@beta.example")


@pytest.mark.parametrize("flag, expected", [("yes", True), ("TRUE", True), ("1", True), ("no", False), ("", False), ("0", False)])
def test_from_rows_reads_the_tax_exempt_flag(flag, expected):
    rows = [{"customer_id": "C-1", "name": "Acme", "country": "DE", "tax_exempt": flag}]

    assert CustomerRegistry.from_rows(rows).registry.get("C-1").tax_exempt is expected


def test_from_rows_collects_errors_by_row_number_and_keeps_going():
    rows = [
        {"customer_id": "C-1", "name": "Acme", "country": "DE"},
        {"customer_id": "C-2", "name": "Beta", "country": "Germany"},
        {"customer_id": "C-1", "name": "Again", "country": "DE"},
        {"customer_id": "C-3", "name": "Cafe", "country": "FR", "tier": "diamond"},
        {"name": "No ID", "country": "FR"},
        {"customer_id": "C-5", "name": "Echo", "country": "FR", "credit_limit": "lots"},
    ]

    result = CustomerRegistry.from_rows(rows)

    assert result.registry.customer_ids() == ("C-1",)
    assert [error.row for error in result.errors] == [2, 3, 4, 5, 6]
    assert "country" in result.errors[0].message
    assert "already" in result.errors[1].message
    assert "tier" in result.errors[2].message
    assert "customer_id" in result.errors[3].message
    assert "credit_limit" in result.errors[4].message
