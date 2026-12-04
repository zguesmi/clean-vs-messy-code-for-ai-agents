"""The jurisdictions the library ships with."""

from decimal import Decimal

from invoicing.tax.rates import TaxRates
from invoicing.tax.table import TaxTable

# Example rates for the jurisdictions the library ships with. They are sample
# figures for this library, not tax advice. The standard rate is for most goods
# and the reduced rate for food, books and similar goods.
SAMPLE_RATES = {
    "AT": TaxRates(standard=Decimal("0.20"), reduced=Decimal("0.10")),
    "BE": TaxRates(standard=Decimal("0.21"), reduced=Decimal("0.06")),
    "CH": TaxRates(standard=Decimal("0.081"), reduced=Decimal("0.026")),
    "DE": TaxRates(standard=Decimal("0.19"), reduced=Decimal("0.07")),
    "DK": TaxRates(standard=Decimal("0.25"), reduced=Decimal("0.25")),
    "ES": TaxRates(standard=Decimal("0.21"), reduced=Decimal("0.10")),
    "FR": TaxRates(standard=Decimal("0.20"), reduced=Decimal("0.055")),
    "GB": TaxRates(standard=Decimal("0.20"), reduced=Decimal("0.05")),
    "IE": TaxRates(standard=Decimal("0.23"), reduced=Decimal("0.135")),
    "IT": TaxRates(standard=Decimal("0.22"), reduced=Decimal("0.10")),
    "NL": TaxRates(standard=Decimal("0.21"), reduced=Decimal("0.09")),
    "PL": TaxRates(standard=Decimal("0.23"), reduced=Decimal("0.08")),
    "PT": TaxRates(standard=Decimal("0.23"), reduced=Decimal("0.06")),
    "SE": TaxRates(standard=Decimal("0.25"), reduced=Decimal("0.12")),
    # United States: sales tax by state. Food and books are mostly not taxed.
    "US-CA": TaxRates(standard=Decimal("0.0725"), reduced=Decimal("0")),
    "US-FL": TaxRates(standard=Decimal("0.06"), reduced=Decimal("0")),
    "US-NY": TaxRates(standard=Decimal("0.04"), reduced=Decimal("0")),
    "US-OR": TaxRates(standard=Decimal("0"), reduced=Decimal("0")),
    "US-TX": TaxRates(standard=Decimal("0.0625"), reduced=Decimal("0")),
    "US-WA": TaxRates(standard=Decimal("0.065"), reduced=Decimal("0")),
}

# The default seller lives in Germany, so sales to businesses in other EU countries are reverse charged.
DEFAULT_TAX_TABLE = TaxTable(SAMPLE_RATES, home_country="DE")
