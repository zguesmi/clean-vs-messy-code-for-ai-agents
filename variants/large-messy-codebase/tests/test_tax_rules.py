from datetime import date
from decimal import Decimal

import pytest

from conftest import make_customer
from invoicing import (
    DEFAULT_TAX_TABLE,
    Address,
    Customer,
    Invoice,
    LineItem,
    TaxCategory,
    TaxRates,
    TaxTable,
    UnknownJurisdictionError,
    render_invoice,
)

RATES_OLD = TaxRates(standard=Decimal("0.19"), reduced=Decimal("0.07"))
RATES_COVID = TaxRates(standard=Decimal("0.16"), reduced=Decimal("0.05"))


def _vat_customer(name, country, vat_id):
    return Customer("C-9", name, Address(country), vat_id=vat_id)


def _invoice(customer, day=date(2026, 3, 2), table=DEFAULT_TAX_TABLE, amount="100.00"):
    invoice = Invoice(customer, issue_date=day, tax_table=table)
    invoice.add(LineItem("Chair", Decimal(amount), 1))
    return invoice


def test_tax_rates_with_standard_changes_one_rate():
    rates = RATES_OLD.with_standard(Decimal("0.20"))

    assert (rates.standard, rates.reduced) == (Decimal("0.20"), Decimal("0.07"))


def test_tax_rates_with_reduced_changes_one_rate():
    assert RATES_OLD.with_reduced(Decimal("0.09")).reduced == Decimal("0.09")


def test_tax_rates_are_all_zero_when_nothing_is_taxed():
    assert TaxRates(Decimal("0"), Decimal("0")).is_zero
    assert not RATES_OLD.is_zero


def test_table_lists_its_jurisdictions_sorted():
    table = TaxTable({"fr": RATES_OLD, "DE": RATES_OLD, "US-CA": RATES_OLD})

    assert table.jurisdictions() == ("DE", "FR", "US-CA")


def test_default_table_covers_the_shipped_countries():
    for country in ("DE", "FR", "GB", "NL", "AT", "BE", "ES", "IT", "PL", "SE", "DK", "IE", "PT", "CH"):
        assert DEFAULT_TAX_TABLE.covers(Address(country)), country


def test_default_table_has_state_rates_for_the_united_states():
    for region in ("CA", "NY", "OR", "TX", "WA", "FL"):
        assert DEFAULT_TAX_TABLE.covers(Address("US", region)), region


def test_us_state_without_its_own_rates_is_not_covered():
    assert not DEFAULT_TAX_TABLE.covers(Address("US", "ZZ"))


def test_rate_change_applies_from_its_effective_day():
    table = TaxTable({"DE": RATES_OLD}).with_change("DE", RATES_COVID, date(2026, 7, 1))

    before = _invoice(make_customer(), date(2026, 6, 30), table)
    after = _invoice(make_customer(), date(2026, 7, 1), table)

    assert before.tax == Decimal("19.00")
    assert after.tax == Decimal("16.00")


def test_a_later_rate_change_wins_over_an_earlier_one():
    table = (
        TaxTable({"DE": RATES_OLD})
        .with_change("DE", RATES_COVID, date(2026, 7, 1))
        .with_change("DE", RATES_OLD, date(2027, 1, 1))
    )

    assert _invoice(make_customer(), date(2026, 12, 31), table).tax == Decimal("16.00")
    assert _invoice(make_customer(), date(2027, 1, 1), table).tax == Decimal("19.00")


def test_rate_changes_may_be_added_in_any_order():
    table = (
        TaxTable({"DE": RATES_OLD})
        .with_change("DE", RATES_OLD, date(2027, 1, 1))
        .with_change("DE", RATES_COVID, date(2026, 7, 1))
    )

    assert _invoice(make_customer(), date(2026, 8, 1), table).tax == Decimal("16.00")


def test_with_change_does_not_change_the_original_table():
    original = TaxTable({"DE": RATES_OLD})

    original.with_change("DE", RATES_COVID, date(2026, 7, 1))

    assert _invoice(make_customer(), date(2026, 8, 1), original).tax == Decimal("19.00")


def test_with_change_for_an_unknown_jurisdiction_is_an_error():
    with pytest.raises(UnknownJurisdictionError):
        TaxTable({"DE": RATES_OLD}).with_change("FR", RATES_COVID, date(2026, 7, 1))


def test_table_without_a_day_uses_the_current_rates():
    table = TaxTable({"DE": RATES_OLD}).with_change("DE", RATES_COVID, date(2026, 7, 1))

    assert table.rates_for(Address("DE")) == RATES_OLD


def test_table_gives_the_rates_of_a_day():
    table = TaxTable({"DE": RATES_OLD}).with_change("DE", RATES_COVID, date(2026, 7, 1))

    assert table.rates_for(Address("DE"), date(2026, 7, 1)) == RATES_COVID
    assert table.rates_for(Address("DE"), date(2026, 6, 30)) == RATES_OLD


def test_reverse_charge_applies_to_a_vat_registered_customer_in_another_eu_country():
    customer = _vat_customer("Paris SA", "FR", "FR12345678901")

    invoice = _invoice(customer)

    assert invoice.tax == Decimal("0.00")
    assert invoice.total == Decimal("100.00")


def test_no_reverse_charge_inside_the_home_country():
    customer = _vat_customer("Berlin GmbH", "DE", "DE123456789")

    assert _invoice(customer).tax == Decimal("19.00")


def test_no_reverse_charge_without_a_vat_id():
    assert _invoice(make_customer("C-9", "Paris SA", country="FR")).tax == Decimal("20.00")


def test_no_reverse_charge_for_a_vat_id_outside_the_eu():
    customer = _vat_customer("London Ltd", "GB", "GB123456789")

    assert _invoice(customer).tax == Decimal("20.00")


def test_no_reverse_charge_when_the_table_has_no_home_country():
    customer = _vat_customer("Paris SA", "FR", "FR12345678901")
    table = TaxTable({"FR": TaxRates(Decimal("0.20"), Decimal("0.055"))})

    assert _invoice(customer, table=table).tax == Decimal("20.00")


def test_reverse_charge_needs_no_rates_for_the_customer_country():
    customer = _vat_customer("Lisbon Lda", "PT", "PT123456789")
    table = TaxTable({"DE": RATES_OLD}, home_country="DE")

    assert _invoice(customer, table=table).tax == Decimal("0.00")


def test_rendered_invoice_names_the_reverse_charge():
    customer = _vat_customer("Paris SA", "FR", "FR12345678901")

    text = render_invoice(_invoice(customer))

    assert "Reverse charge" in text
    assert "Tax standard" not in text


def test_totals_report_the_effective_tax_rate():
    invoice = _invoice(make_customer(), amount="100.00")
    invoice.add(LineItem("Book", Decimal("100.00"), 1, TaxCategory.REDUCED))

    assert invoice.totals.effective_tax_rate == Decimal("0.13")


def test_effective_tax_rate_of_untaxed_totals_is_zero():
    assert _invoice(make_customer(tax_exempt=True)).totals.effective_tax_rate == Decimal("0")


def test_effective_tax_rate_of_an_empty_invoice_is_zero():
    assert Invoice(make_customer()).totals.effective_tax_rate == Decimal("0")
