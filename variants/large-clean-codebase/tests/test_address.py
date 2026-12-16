import pytest

from invoicing import Address


def test_address_keeps_the_country_and_region_codes_in_upper_case():
    address = Address(" de ", " by ")

    assert (address.country, address.region) == ("DE", "BY")
    assert address.code == "DE-BY"


def test_address_without_details_has_no_postal_lines():
    assert Address("DE").format_lines() == ("DE",)


def test_address_formats_street_postal_code_and_city():
    address = Address("DE", street="Hauptstr. 1", city="Berlin", postal_code="10115")

    assert address.format_lines() == ("Hauptstr. 1", "10115 Berlin", "DE")


def test_address_with_a_region_shows_it_on_the_country_line():
    address = Address("US", "ca", "1 Main St", "Fresno", "93650")

    assert address.format_lines() == ("1 Main St", "Fresno CA 93650", "US")


def test_address_with_only_a_city_shows_the_city():
    assert Address("FR", city="Paris").format_lines() == ("Paris", "FR")


@pytest.mark.parametrize(
    "country, text, stored",
    [
        ("DE", "10115", "10115"),
        ("FR", " 75001 ", "75001"),
        ("NL", "1012ab", "1012 AB"),
        ("NL", "1012 AB", "1012 AB"),
        ("GB", "sw1a1aa", "SW1A 1AA"),
        ("GB", "M1 1AE", "M1 1AE"),
        ("US", "93650", "93650"),
        ("US", "93650-1234", "93650-1234"),
        ("CH", "8001", "8001"),
    ],
)
def test_postal_codes_are_checked_and_stored_in_a_standard_form(country, text, stored):
    assert Address(country, postal_code=text).postal_code == stored


@pytest.mark.parametrize(
    "country, text",
    [("DE", "1011"), ("DE", "ABCDE"), ("FR", "7500"), ("NL", "1012"), ("GB", "12345"), ("US", "9365"), ("US", "93650-12")],
)
def test_bad_postal_codes_are_rejected(country, text):
    with pytest.raises(ValueError):
        Address(country, postal_code=text)


def test_addresses_with_the_same_fields_are_equal():
    assert Address("DE", city="Berlin") == Address("de", city="Berlin")


def test_domestic_means_the_same_country():
    assert Address("DE", city="Berlin").is_domestic(Address("DE", city="Munich"))
    assert not Address("DE").is_domestic(Address("FR"))
