from decimal import Decimal

import pytest

from conftest import make_customer
from invoicing import Address, Customer, CustomerTier


def _customer(**fields):
    return Customer("C-1", "Acme Ltd", Address("DE"), **fields)


def test_customer_has_no_email_or_vat_id_by_default():
    customer = _customer()

    assert customer.email == ""
    assert customer.vat_id == ""
    assert customer.vat_country == ""


def test_email_is_trimmed_and_lower_cased():
    assert _customer(email="  Billing@Acme.EXAMPLE ").email == "billing@acme.example"


@pytest.mark.parametrize("email", ["billing", "billing@", "@acme.example", "a b@acme.example", "a@acme", "a@@acme.example"])
def test_bad_emails_are_rejected(email):
    with pytest.raises(ValueError):
        _customer(email=email)


def test_vat_id_is_stored_without_separators_in_upper_case():
    customer = _customer(vat_id="fr 12.345-678901")

    assert customer.vat_id == "FR12345678901"
    assert customer.vat_country == "FR"


@pytest.mark.parametrize("vat_id", ["1234567", "D", "DE", "DE-", "DE!234", "DE12345678901234567"])
def test_bad_vat_ids_are_rejected(vat_id):
    with pytest.raises(ValueError):
        _customer(vat_id=vat_id)


def test_with_tier_returns_a_changed_copy():
    customer = _customer()

    gold = customer.with_tier(CustomerTier.GOLD)

    assert gold.tier is CustomerTier.GOLD
    assert customer.tier is CustomerTier.STANDARD
    assert gold.customer_id == customer.customer_id


def test_with_credit_limit_returns_a_changed_copy():
    customer = _customer()

    raised = customer.with_credit_limit(Decimal("7500.00"))

    assert raised.credit_limit == Decimal("7500.00")
    assert customer.credit_limit is None


def test_with_credit_limit_none_goes_back_to_the_tier_limit():
    assert _customer(credit_limit=Decimal("10")).with_credit_limit(None).credit_limit is None


def test_display_name_shows_name_and_id():
    assert make_customer("C-9", "Beta GmbH").display_name == "Beta GmbH (C-9)"
