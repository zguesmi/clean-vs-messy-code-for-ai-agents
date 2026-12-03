from decimal import Decimal

import pytest

from conftest import make_customer
from invoicing import Address, Customer, CustomerRegistry, InvoicingError


def test_registry_starts_empty():
    registry = CustomerRegistry()

    assert len(registry) == 0
    assert list(registry) == []


def test_registry_holds_customers_given_at_creation():
    first, second = make_customer("C-1"), make_customer("C-2", "Beta GmbH")

    registry = CustomerRegistry([first, second])

    assert len(registry) == 2
    assert list(registry) == [first, second]


def test_add_makes_a_customer_available_by_id():
    registry = CustomerRegistry()
    customer = make_customer("C-7")

    registry.add(customer)

    assert registry.get("C-7") == customer
    assert "C-7" in registry


def test_get_ignores_spaces_around_the_id():
    registry = CustomerRegistry([make_customer("C-7")])

    assert registry.get("  C-7 ").customer_id == "C-7"
    assert " C-7 " in registry


def test_get_raises_for_an_unknown_id():
    registry = CustomerRegistry([make_customer("C-1")])

    with pytest.raises(InvoicingError, match="C-9"):
        registry.get("C-9")


def test_add_rejects_a_taken_id():
    registry = CustomerRegistry([make_customer("C-1")])

    with pytest.raises(InvoicingError, match="C-1"):
        registry.add(make_customer("C-1", "Other name"))
    assert len(registry) == 1


def test_creating_a_registry_with_duplicate_ids_fails():
    with pytest.raises(InvoicingError):
        CustomerRegistry([make_customer("C-1"), make_customer("C-1")])


def test_membership_test_rejects_other_types():
    registry = CustomerRegistry([make_customer("C-1")])

    assert 42 not in registry
    assert None not in registry


def test_find_matches_part_of_a_name_ignoring_case():
    acme = make_customer("C-1", "Acme Ltd")
    beta = make_customer("C-2", "Beta GmbH")
    acme_two = make_customer("C-3", "Big ACME Trading")
    registry = CustomerRegistry([acme, beta, acme_two])

    assert registry.find("acme") == (acme, acme_two)


def test_find_with_no_match_gives_an_empty_tuple():
    registry = CustomerRegistry([make_customer("C-1")])

    assert registry.find("zzz") == ()


def test_find_with_empty_text_gives_every_customer():
    registry = CustomerRegistry([make_customer("C-1"), make_customer("C-2", "Beta")])

    assert len(registry.find("")) == 2


def test_find_ignores_spaces_around_the_text():
    registry = CustomerRegistry([make_customer("C-1", "Acme Ltd")])

    assert len(registry.find("  acme ")) == 1


def test_customer_credit_limit_defaults_to_none():
    assert make_customer().credit_limit is None


def test_customer_keeps_a_credit_limit():
    assert make_customer(credit_limit=Decimal("250.00")).credit_limit == Decimal("250.00")


def test_customer_accepts_a_zero_credit_limit():
    assert make_customer(credit_limit=Decimal("0")).credit_limit == Decimal("0")


def test_customer_rejects_a_negative_credit_limit():
    with pytest.raises(ValueError):
        make_customer(credit_limit=Decimal("-1"))


def test_customer_rejects_a_float_credit_limit():
    with pytest.raises(TypeError):
        Customer("C-1", "Acme", Address("DE"), credit_limit=100.0)
