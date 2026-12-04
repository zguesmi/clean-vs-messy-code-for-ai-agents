import pytest

from invoicing import Address, Customer, CustomerTier


def test_address_normalizes_country_and_region_to_upper_case():
    address = Address("us", "ca")

    assert address == Address("US", "CA")


def test_address_region_is_optional():
    assert Address("DE").region == ""


@pytest.mark.parametrize("country", ["", "D", "DEU", "1A"])
def test_address_rejects_country_that_is_not_two_letters(country):
    with pytest.raises(ValueError):
        Address(country)


def test_customer_defaults_to_standard_tier_and_is_taxable():
    customer = Customer("C-1", "Acme Ltd", Address("DE"))

    assert customer.tier is CustomerTier.STANDARD
    assert customer.tax_exempt is False


def test_customer_strips_surrounding_whitespace_from_id_and_name():
    customer = Customer("  C-1 ", " Acme Ltd ", Address("DE"))

    assert (customer.customer_id, customer.name) == ("C-1", "Acme Ltd")


@pytest.mark.parametrize("customer_id, name", [("", "Acme Ltd"), ("C-1", "  ")])
def test_customer_requires_id_and_name(customer_id, name):
    with pytest.raises(ValueError):
        Customer(customer_id, name, Address("DE"))


def test_customer_tier_can_be_given_by_name():
    customer = Customer("C-1", "Acme Ltd", Address("DE"), tier=CustomerTier("gold"))

    assert customer.tier is CustomerTier.GOLD
