"""Tax categories, tax rates, and the table that maps addresses to rates."""

from collections.abc import Mapping
from dataclasses import dataclass
from decimal import Decimal
from enum import Enum

from invoicing.customer import Address
from invoicing.errors import UnknownJurisdictionError
from invoicing.money import ZERO, to_decimal


class TaxCategory(Enum):
    """How a product is taxed.

    STANDARD and REDUCED use the rates of the customer's jurisdiction.
    ZERO is never taxed, whatever the jurisdiction.
    """

    STANDARD = "standard"
    REDUCED = "reduced"
    ZERO = "zero"


@dataclass(frozen=True)
class TaxRates:
    """Tax rates of one jurisdiction, as fractions: Decimal("0.19") is 19%."""

    standard: Decimal
    reduced: Decimal

    def __post_init__(self) -> None:
        for field in ("standard", "reduced"):
            rate = to_decimal(getattr(self, field), field)
            if not ZERO <= rate <= Decimal("1"):
                raise ValueError(f"{field} rate must be between 0 and 1, got {rate}")
            object.__setattr__(self, field, rate)

    def rate_for(self, category: TaxCategory) -> Decimal:
        """Return the rate that applies to goods of the given category."""
        if category is TaxCategory.STANDARD:
            return self.standard
        if category is TaxCategory.REDUCED:
            return self.reduced
        return ZERO


class TaxTable:
    """Tax rates by jurisdiction.

    Keys are a country code ("DE") or a country and region code joined by a
    hyphen ("US-CA"). Region rates win over country rates.
    """

    def __init__(self, rates_by_jurisdiction: Mapping[str, TaxRates]) -> None:
        self._rates = {key.strip().upper(): rates for key, rates in rates_by_jurisdiction.items()}

    def rates_for(self, address: Address) -> TaxRates:
        """Return the rates for an address, or raise UnknownJurisdictionError."""
        for key in _jurisdiction_keys(address):
            if key in self._rates:
                return self._rates[key]
        raise UnknownJurisdictionError(f"no tax rates for {address.country} {address.region}".strip())

    def covers(self, address: Address) -> bool:
        """Return True if the table has rates for the address."""
        return any(key in self._rates for key in _jurisdiction_keys(address))


def _jurisdiction_keys(address: Address) -> list[str]:
    """Keys to look up, most specific first."""
    if address.region:
        return [f"{address.country}-{address.region}", address.country]
    return [address.country]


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
