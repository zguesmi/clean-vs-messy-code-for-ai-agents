"""The tax table: rates by jurisdiction."""

from collections.abc import Mapping

from invoicing.core.errors import UnknownJurisdictionError
from invoicing.customers.address import Address
from invoicing.tax.rates import TaxRates


class TaxTable:
    """Tax rates by jurisdiction.

    Keys are a country code ("DE") or a country and region code joined by a
    hyphen ("US-CA"). Region rates win over country rates.
    """

    def __init__(self, rates_by_jurisdiction: Mapping[str, TaxRates]) -> None:
        self._rates = {key.strip().upper(): rates for key, rates in rates_by_jurisdiction.items()}

    def jurisdiction_for(self, address: Address) -> str:
        """Return the key of the jurisdiction that taxes the address.

        Raise UnknownJurisdictionError if the table has no rates for it.
        """
        for key in jurisdiction_keys(address):
            if key in self._rates:
                return key
        raise UnknownJurisdictionError(f"no tax rates for {address.country} {address.region}".strip())

    def rates_for(self, address: Address) -> TaxRates:
        """Return the rates for an address, or raise UnknownJurisdictionError."""
        return self._rates[self.jurisdiction_for(address)]

    def covers(self, address: Address) -> bool:
        """Return True if the table has rates for the address."""
        return any(key in self._rates for key in jurisdiction_keys(address))


def jurisdiction_keys(address: Address) -> list[str]:
    """Keys to look up for an address, most specific first."""
    if address.region:
        return [address.code, address.country]
    return [address.country]
