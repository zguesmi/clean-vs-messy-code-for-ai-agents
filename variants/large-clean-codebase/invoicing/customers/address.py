"""Billing addresses."""

import re
from dataclasses import dataclass

# Postal code pattern per country, applied to the code without spaces. Countries
# that are not listed accept any code of up to MAX_POSTAL_LENGTH characters.
_POSTAL_PATTERNS = {
    "DE": re.compile(r"\d{5}"),
    "FR": re.compile(r"\d{5}"),
    "NL": re.compile(r"\d{4}[A-Z]{2}"),
    "GB": re.compile(r"[A-Z]{1,2}\d[A-Z\d]?\d[A-Z]{2}"),
    "US": re.compile(r"\d{5}(-\d{4})?"),
    "CH": re.compile(r"\d{4}"),
}
MAX_POSTAL_LENGTH = 12

# Countries that write the region between the city and the postal code.
_REGION_BEFORE_POSTAL = {"US", "CA", "AU"}


@dataclass(frozen=True)
class Address:
    """Billing address.

    country is a two-letter country code such as "DE" or "US". region is an
    optional state or province code such as "CA". Both are stored in upper case.
    Tax rules need only country and region. street, city and postal_code are
    for the text on documents. A postal code is checked against the format of
    its country and stored in the usual form: "1012 AB" in the Netherlands and
    "SW1A 1AA" in Britain.
    """

    country: str
    region: str = ""
    street: str = ""
    city: str = ""
    postal_code: str = ""

    def __post_init__(self) -> None:
        country = self.country.strip().upper()
        if len(country) != 2 or not country.isalpha():
            raise ValueError(f"country must be a two-letter code, got {self.country!r}")
        object.__setattr__(self, "country", country)
        object.__setattr__(self, "region", self.region.strip().upper())
        object.__setattr__(self, "street", self.street.strip())
        object.__setattr__(self, "city", self.city.strip())
        object.__setattr__(self, "postal_code", _normalize_postal_code(country, self.postal_code))

    @property
    def code(self) -> str:
        """The country and region joined by a hyphen, such as "US-CA". Just the country without a region."""
        return f"{self.country}-{self.region}" if self.region else self.country

    def is_domestic(self, other: "Address") -> bool:
        """Return True if both addresses are in the same country."""
        return self.country == other.country

    def label(self, name: str) -> tuple[str, ...]:
        """Return the lines of a mailing label: the name, then the address lines, in upper case.

        Postal services read upper case best. Lines without content are left out.
        """
        return tuple(line.upper() for line in (name.strip(), *self.format_lines()) if line)

    def one_line(self) -> str:
        """Return the address as one line, the lines of format_lines joined by commas."""
        return ", ".join(self.format_lines())

    def format_lines(self) -> tuple[str, ...]:
        """Return the address as lines of text: street, postal line and country.

        Lines without content are left out. The postal line has the city and
        the postal code, in the order the country uses.
        """
        lines = [self.street, self._postal_line(), self.country]
        return tuple(line for line in lines if line)

    def _postal_line(self) -> str:
        if self.country in _REGION_BEFORE_POSTAL:
            parts = [self.city, self.region, self.postal_code]
        else:
            parts = [self.postal_code, self.city]
        return " ".join(part for part in parts if part)


def _normalize_postal_code(country: str, text: str) -> str:
    code = text.strip().upper()
    if not code:
        return ""
    compact = code.replace(" ", "")
    pattern = _POSTAL_PATTERNS.get(country)
    if pattern is None:
        if len(code) > MAX_POSTAL_LENGTH:
            raise ValueError(f"postal code is longer than {MAX_POSTAL_LENGTH} characters")
        return code
    if not pattern.fullmatch(compact):
        raise ValueError(f"{text!r} is not a postal code of {country}")
    if country == "NL":
        return f"{compact[:4]} {compact[4:]}"
    if country == "GB":
        return f"{compact[:-3]} {compact[-3:]}"
    return compact
