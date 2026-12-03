"""The jurisdictions the library ships with."""

from decimal import Decimal

from invoicing.tax.rates import TaxRates
from invoicing.tax.table import TaxTable

# Example rates for the jurisdictions the library ships with. They are sample
# figures for this library, not tax advice.
DEFAULT_TAX_TABLE = TaxTable(
    {
        "DE": TaxRates(standard=Decimal("0.19"), reduced=Decimal("0.07")),
        "FR": TaxRates(standard=Decimal("0.20"), reduced=Decimal("0.055")),
        "GB": TaxRates(standard=Decimal("0.20"), reduced=Decimal("0.05")),
        "NL": TaxRates(standard=Decimal("0.21"), reduced=Decimal("0.09")),
        "US-CA": TaxRates(standard=Decimal("0.0725"), reduced=Decimal("0")),
        "US-NY": TaxRates(standard=Decimal("0.04"), reduced=Decimal("0")),
        "US-OR": TaxRates(standard=Decimal("0"), reduced=Decimal("0")),
    }
)
