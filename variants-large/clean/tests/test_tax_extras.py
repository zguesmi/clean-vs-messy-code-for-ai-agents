from datetime import date
from decimal import Decimal

import pytest

from conftest import make_customer
from invoicing import (
    DEFAULT_TAX_TABLE,
    EU_COUNTRIES,
    Address,
    Customer,
    TaxCategory,
    TaxLine,
    TaxRates,
    TaxTable,
    UnknownJurisdictionError,
    describe_category,
    explain_treatment,
    jurisdiction_name,
    merge_tax_lines,
    net_from_gross,
    parse_category,
    tax_from_gross,
    tax_summary,
)

RATES = TaxRates(Decimal("0.19"), Decimal("0.07"))
CHANGED = TaxRates(Decimal("0.16"), Decimal("0.05"))


def test_categories_have_labels_and_descriptions():
    assert TaxCategory.REDUCED.label == "Reduced"
    assert TaxCategory.STANDARD.is_taxable and not TaxCategory.ZERO.is_taxable
    assert all(describe_category(category) for category in TaxCategory)


@pytest.mark.parametrize("text, category", [("standard", TaxCategory.STANDARD), (" REDUCED ", TaxCategory.REDUCED), ("Zero", TaxCategory.ZERO)])
def test_parse_category_ignores_case_and_spaces(text, category):
    assert parse_category(text) is category


def test_parse_category_rejects_other_text():
    with pytest.raises(ValueError, match="expected one of"):
        parse_category("super reduced")


def test_rates_from_percent():
    assert TaxRates.from_percent(19, 7) == RATES
    assert TaxRates.from_percent(Decimal("7.25"), 0).standard == Decimal("0.0725")


def test_rates_describe_themselves_in_percent():
    assert RATES.describe() == "standard 19%, reduced 7%"
    assert TaxRates(Decimal("0.0725"), Decimal("0.055")).describe() == "standard 7.25%, reduced 5.5%"


def test_rates_spread_and_difference():
    assert RATES.spread == Decimal("0.12")
    assert RATES.difference(RATES) is None
    assert RATES.difference(TaxRates(Decimal("0.21"), Decimal("0.05"))) == TaxRates(Decimal("0.02"), Decimal("0"))


def test_default_table_covers_all_eu_countries_and_all_us_states():
    assert all(DEFAULT_TAX_TABLE.covers(Address(country)) for country in EU_COUNTRIES)
    assert len([key for key in DEFAULT_TAX_TABLE.jurisdictions() if key.startswith("US-")]) == 50


def test_default_table_keeps_the_original_sample_rates():
    assert DEFAULT_TAX_TABLE.rates_for(Address("DE")) == RATES
    assert DEFAULT_TAX_TABLE.rates_for(Address("FR")).standard == Decimal("0.20")
    assert DEFAULT_TAX_TABLE.rates_for(Address("US", "CA")).standard == Decimal("0.0725")


def test_japan_is_still_not_covered():
    assert not DEFAULT_TAX_TABLE.covers(Address("JP"))


def test_jurisdiction_names():
    assert jurisdiction_name("de") == "Germany"
    assert jurisdiction_name("US-CA") == "California, United States"
    assert jurisdiction_name("xx") == "XX"


def test_countries_of_a_table():
    table = TaxTable({"DE": RATES, "US-CA": RATES, "US-NY": RATES})

    assert table.countries() == ("DE", "US")


def test_with_rates_adds_and_replaces_a_jurisdiction():
    table = TaxTable({"DE": RATES}).with_rates("fr", CHANGED).with_rates("DE", CHANGED)

    assert table.jurisdictions() == ("DE", "FR")
    assert table.rates_for(Address("DE")) == CHANGED


def test_without_removes_a_jurisdiction_and_its_changes():
    table = TaxTable({"DE": RATES, "FR": RATES}).with_change("FR", CHANGED, date(2026, 7, 1)).without("fr")

    assert table.jurisdictions() == ("DE",)
    with pytest.raises(UnknownJurisdictionError):
        table.without("FR")


def test_history_lists_the_rates_over_time():
    table = TaxTable({"DE": RATES}).with_change("DE", CHANGED, date(2026, 7, 1))

    assert table.history("de") == ((None, RATES), (date(2026, 7, 1), CHANGED))
    with pytest.raises(UnknownJurisdictionError):
        table.history("FR")


def test_changes_on_a_day():
    table = TaxTable({"DE": RATES, "FR": RATES}).with_change("DE", CHANGED, date(2026, 7, 1))

    assert table.changes_on(date(2026, 7, 1)) == {"DE": CHANGED}
    assert table.changes_on(date(2026, 7, 2)) == {}


def test_explain_treatment_for_each_case():
    taxed = make_customer("C-1", "Berlin GmbH")
    exempt = make_customer("C-2", "Charity", tax_exempt=True)
    reverse = Customer("C-3", "Paris SA", Address("FR"), vat_id="FR12345678901")

    assert explain_treatment(None, DEFAULT_TAX_TABLE) == "Documents without a customer carry no tax."
    assert explain_treatment(exempt, DEFAULT_TAX_TABLE) == "Charity is tax exempt, so documents carry no tax."
    assert "reverse charge" in explain_treatment(reverse, DEFAULT_TAX_TABLE)
    assert explain_treatment(taxed, DEFAULT_TAX_TABLE) == "Berlin GmbH is taxed in DE: standard 19%, reduced 7%."


def test_explain_treatment_uses_the_rates_of_the_day():
    table = TaxTable({"DE": RATES}).with_change("DE", CHANGED, date(2026, 7, 1))

    assert "standard 16%" in explain_treatment(make_customer(), table, date(2026, 8, 1))


def test_net_and_tax_from_a_gross_amount():
    assert net_from_gross(Decimal("119.00"), Decimal("0.19")) == Decimal("100.00")
    assert tax_from_gross(Decimal("119.00"), Decimal("0.19")) == Decimal("19.00")
    assert net_from_gross(Decimal("10.00"), Decimal("0")) == Decimal("10.00")


def test_net_and_tax_from_gross_add_back_up_to_the_gross():
    gross = Decimal("9.99")

    assert net_from_gross(gross, Decimal("0.07")) + tax_from_gross(gross, Decimal("0.07")) == gross


def test_tax_summary_adds_the_lines():
    lines = [TaxLine(TaxCategory.STANDARD, Decimal("0.19"), Decimal("100.00"), Decimal("19.00")), TaxLine(TaxCategory.REDUCED, Decimal("0.07"), Decimal("100.00"), Decimal("7.00"))]

    summary = tax_summary(lines)

    assert (summary.taxable, summary.tax, summary.average_rate) == (Decimal("200.00"), Decimal("26.00"), Decimal("0.13"))
    assert tax_summary([]).average_rate == Decimal("0")


def test_merge_tax_lines_joins_equal_category_and_rate():
    standard = TaxLine(TaxCategory.STANDARD, Decimal("0.19"), Decimal("100.00"), Decimal("19.00"))
    other_rate = TaxLine(TaxCategory.STANDARD, Decimal("0.20"), Decimal("10.00"), Decimal("2.00"))

    merged = merge_tax_lines([standard, other_rate, standard])

    assert merged == (
        TaxLine(TaxCategory.STANDARD, Decimal("0.19"), Decimal("200.00"), Decimal("38.00")),
        other_rate,
    )
