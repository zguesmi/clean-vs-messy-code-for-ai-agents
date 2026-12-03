"""Billing addresses."""

from dataclasses import dataclass


@dataclass(frozen=True)
class Address:
    """Billing address, reduced to what tax rules need.

    country is a two-letter country code such as "DE" or "US". region is an
    optional state or province code such as "CA". Both are stored in upper case.
    """

    country: str
    region: str = ""

    def __post_init__(self) -> None:
        country = self.country.strip().upper()
        if len(country) != 2 or not country.isalpha():
            raise ValueError(f"country must be a two-letter code, got {self.country!r}")
        object.__setattr__(self, "country", country)
        object.__setattr__(self, "region", self.region.strip().upper())

    @property
    def code(self) -> str:
        """The country and region joined by a hyphen, such as "US-CA". Just the country without a region."""
        return f"{self.country}-{self.region}" if self.region else self.country
