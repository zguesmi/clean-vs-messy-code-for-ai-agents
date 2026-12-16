from decimal import Decimal

import pytest

from invoicing import (
    DEFAULT_TAX_TABLE,
    Address,
    TaxCategory,
    TaxRates,
    TaxTable,
    UnknownJurisdictionError,
)


def test_tax_rates_give_the_rate_for_each_category():
    rates = TaxRates(standard=Decimal("0.19"), reduced=Decimal("0.07"))

    assert rates.rate_for(TaxCategory.STANDARD) == Decimal("0.19")
    assert rates.rate_for(TaxCategory.REDUCED) == Decimal("0.07")


def test_zero_rated_category_is_never_taxed():
    rates = TaxRates(standard=Decimal("0.19"), reduced=Decimal("0.07"))

    assert rates.rate_for(TaxCategory.ZERO) == Decimal("0")


@pytest.mark.parametrize("rate", [Decimal("-0.01"), Decimal("1.01")])
def test_tax_rates_must_be_between_zero_and_one(rate):
    with pytest.raises(ValueError):
        TaxRates(standard=rate, reduced=Decimal("0"))


def test_tax_rates_reject_float():
    with pytest.raises(TypeError):
        TaxRates(standard=0.19, reduced=Decimal("0.07"))


def test_table_finds_rates_by_country():
    rates = TaxRates(standard=Decimal("0.19"), reduced=Decimal("0.07"))
    table = TaxTable({"DE": rates})

    assert table.rates_for(Address("DE", "BY")) == rates


def test_table_prefers_region_rates_over_country_rates():
    country_rates = TaxRates(standard=Decimal("0.05"), reduced=Decimal("0"))
    region_rates = TaxRates(standard=Decimal("0.0725"), reduced=Decimal("0"))
    table = TaxTable({"US": country_rates, "US-CA": region_rates})

    assert table.rates_for(Address("US", "CA")) == region_rates
    assert table.rates_for(Address("US", "TX")) == country_rates


def test_table_keys_are_case_insensitive():
    rates = TaxRates(standard=Decimal("0.0725"), reduced=Decimal("0"))
    table = TaxTable({"us-ca": rates})

    assert table.rates_for(Address("US", "CA")) == rates


def test_table_raises_for_unknown_jurisdiction():
    table = TaxTable({"DE": TaxRates(standard=Decimal("0.19"), reduced=Decimal("0.07"))})

    with pytest.raises(UnknownJurisdictionError):
        table.rates_for(Address("JP"))


def test_table_knows_whether_it_covers_an_address():
    table = TaxTable({"DE": TaxRates(standard=Decimal("0.19"), reduced=Decimal("0.07"))})

    assert table.covers(Address("DE"))
    assert not table.covers(Address("JP"))


@pytest.mark.parametrize(
    "address, standard, reduced",
    [
        (Address("DE"), "0.19", "0.07"),
        (Address("FR"), "0.20", "0.055"),
        (Address("GB"), "0.20", "0.05"),
        (Address("US", "CA"), "0.0725", "0"),
        (Address("US", "OR"), "0", "0"),
    ],
)
def test_default_table_rates(address, standard, reduced):
    rates = DEFAULT_TAX_TABLE.rates_for(address)

    assert rates.standard == Decimal(standard)
    assert rates.reduced == Decimal(reduced)
