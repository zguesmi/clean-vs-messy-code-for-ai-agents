"""The tax table: rates by jurisdiction."""

from bisect import bisect_right
from collections.abc import Iterable, Mapping
from datetime import date
from decimal import Decimal

from invoicing.core.errors import UnknownJurisdictionError
from invoicing.core.money import parse_amount
from invoicing.customers.address import Address
from invoicing.customers.customer import Customer
from invoicing.tax.rates import TaxRates

# Countries of the European Union, for the reverse charge rule.
EU_COUNTRIES = frozenset(
    "AT BE BG CY CZ DE DK EE ES FI FR GR HR HU IE IT LT LU LV MT NL PL PT RO SE SI SK".split()
)


class TaxTable:
    """Tax rates by jurisdiction, with rate changes over time.

    Keys are a country code ("DE") or a country and region code joined by a
    hyphen ("US-CA"). Region rates win over country rates.

    home_country is the country of the seller. It is empty when the seller
    has no home country. Sales to a business in another EU country are
    reverse charged: the seller charges no tax and the buyer pays it. That
    needs a home country.

    A table never changes. with_change returns a new table that has a rate
    change from a given day on.
    """

    def __init__(
        self,
        rates_by_jurisdiction: Mapping[str, TaxRates],
        *,
        home_country: str = "",
        changes: Mapping[str, tuple[tuple[date, TaxRates], ...]] | None = None,
    ) -> None:
        self._rates = {key.strip().upper(): rates for key, rates in rates_by_jurisdiction.items()}
        self._changes = dict(changes or {})
        self._home_country = home_country.strip().upper()

    @property
    def home_country(self) -> str:
        return self._home_country

    def jurisdiction_for(self, address: Address) -> str:
        """Return the key of the jurisdiction that taxes the address.

        Raise UnknownJurisdictionError if the table has no rates for it.
        """
        for key in jurisdiction_keys(address):
            if key in self._rates:
                return key
        raise UnknownJurisdictionError(f"no tax rates for {address.country} {address.region}".strip())

    def jurisdictions(self) -> tuple[str, ...]:
        """Return the keys of all jurisdictions, sorted."""
        return tuple(sorted(self._rates))

    def rates_for(self, address: Address, on: date | None = None) -> TaxRates:
        """Return the rates for an address, or raise UnknownJurisdictionError.

        With a day, the rates that were in force on that day. Without one, the
        rates the table was built with.
        """
        key = self.jurisdiction_for(address)
        if on is None:
            return self._rates[key]
        return self._rates_on(key, on)

    def covers(self, address: Address) -> bool:
        """Return True if the table has rates for the address."""
        return any(key in self._rates for key in jurisdiction_keys(address))

    def with_change(self, jurisdiction: str, rates: TaxRates, effective_from: date) -> "TaxTable":
        """Return a copy of the table where a jurisdiction has other rates from a day on.

        Changes may be added in any order. Raise UnknownJurisdictionError if
        the jurisdiction is not in the table.
        """
        key = jurisdiction.strip().upper()
        if key not in self._rates:
            raise UnknownJurisdictionError(f"no tax rates for {jurisdiction}")
        history = sorted([*self._changes.get(key, ()), (effective_from, rates)], key=lambda change: change[0])
        return TaxTable(self._rates, home_country=self._home_country, changes={**self._changes, key: tuple(history)})

    def with_rates(self, jurisdiction: str, rates: TaxRates) -> "TaxTable":
        """Return a copy of the table that has rates for one more jurisdiction, or other rates for one it has."""
        return TaxTable(
            {**self._rates, jurisdiction.strip().upper(): rates},
            home_country=self._home_country,
            changes=self._changes,
        )

    def without(self, jurisdiction: str) -> "TaxTable":
        """Return a copy of the table without a jurisdiction and its rate changes.

        Raise UnknownJurisdictionError if the table does not have it.
        """
        key = jurisdiction.strip().upper()
        if key not in self._rates:
            raise UnknownJurisdictionError(f"no tax rates for {jurisdiction}")
        rates = {name: value for name, value in self._rates.items() if name != key}
        changes = {name: value for name, value in self._changes.items() if name != key}
        return TaxTable(rates, home_country=self._home_country, changes=changes)

    def history(self, jurisdiction: str) -> tuple[tuple[date | None, TaxRates], ...]:
        """Return the rates of a jurisdiction over time, earliest first.

        The first entry has no day: they are the rates the table was built
        with. Later entries are the rate changes with their first day.

        Raise UnknownJurisdictionError if the table does not have the jurisdiction.
        """
        key = jurisdiction.strip().upper()
        if key not in self._rates:
            raise UnknownJurisdictionError(f"no tax rates for {jurisdiction}")
        return ((None, self._rates[key]), *self._changes.get(key, ()))

    def changes_on(self, day: date) -> dict[str, TaxRates]:
        """Return the jurisdictions whose rates change on a day, with their new rates."""
        return {
            key: rates
            for key, changes in sorted(self._changes.items())
            for effective_from, rates in changes
            if effective_from == day
        }

    def countries(self) -> tuple[str, ...]:
        """Return the countries the table has rates for, sorted. A region such as US-CA counts as its country."""
        return tuple(sorted({key.split("-", 1)[0] for key in self._rates}))

    def to_rows(self) -> list[dict[str, str]]:
        """Return the rates the table was built with as rows of text fields: jurisdiction, standard and reduced, as percentages.

        Rate changes over time and the home country are not part of the rows.
        """
        return [
            {
                "jurisdiction": key,
                "standard": f"{(self._rates[key].standard * 100).normalize():f}",
                "reduced": f"{(self._rates[key].reduced * 100).normalize():f}",
            }
            for key in sorted(self._rates)
        ]

    @classmethod
    def from_rows(cls, rows: Iterable[Mapping[str, str]], *, home_country: str = "") -> "TaxTable":
        """Build a table from rows with jurisdiction, standard and reduced as percentages, such as "19" and "7".

        Raises:
            ValueError: If a row misses a field, a percentage is not a number, or a jurisdiction is listed twice.
        """
        rates: dict[str, TaxRates] = {}
        for number, row in enumerate(rows, start=1):
            for field in ("jurisdiction", "standard", "reduced"):
                if not row.get(field, "").strip():
                    raise ValueError(f"row {number} is missing {field}")
            key = row["jurisdiction"].strip().upper()
            if key in rates:
                raise ValueError(f"row {number} lists {key} again")
            try:
                rates[key] = TaxRates.from_percent(parse_amount(row["standard"]), parse_amount(row["reduced"]))
            except ValueError as error:
                raise ValueError(f"row {number}: {error}") from None
        return cls(rates, home_country=home_country)

    def differences_to(self, other: "TaxTable") -> dict[str, str]:
        """Say how another table differs from this one, by jurisdiction: "added", "removed" or "changed".

        Jurisdictions that are equal in both are left out. Rate changes over time are not compared.
        """
        differences = {}
        for key in sorted(set(self._rates) | set(other._rates)):
            if key not in self._rates:
                differences[key] = "added"
            elif key not in other._rates:
                differences[key] = "removed"
            elif self._rates[key] != other._rates[key]:
                differences[key] = "changed"
        return differences

    def highest_standard_rate(self) -> tuple[str, Decimal] | None:
        """Return the jurisdiction with the highest standard rate and that rate, or None for an empty table.

        On a tie the jurisdiction that sorts first wins.
        """
        if not self._rates:
            return None
        key = min(self._rates, key=lambda name: (-self._rates[name].standard, name))
        return key, self._rates[key].standard

    def zero_tax_jurisdictions(self) -> tuple[str, ...]:
        """Return the jurisdictions where neither rate charges tax, sorted."""
        return tuple(key for key in sorted(self._rates) if self._rates[key].is_zero)

    def is_reverse_charge(self, customer: Customer) -> bool:
        """Return True if sales to the customer are reverse charged.

        That is the case when the table has a home country, and the customer
        has a VAT ID of another EU country and lives in an EU country.
        """
        return bool(
            self._home_country
            and customer.vat_id
            and customer.vat_country in EU_COUNTRIES
            and customer.vat_country != self._home_country
            and customer.address.country in EU_COUNTRIES
        )

    def _rates_on(self, key: str, on: date) -> TaxRates:
        history = self._changes.get(key, ())
        position = bisect_right([day for day, _ in history], on)
        return history[position - 1][1] if position else self._rates[key]


def jurisdiction_keys(address: Address) -> list[str]:
    """Keys to look up for an address, most specific first."""
    if address.region:
        return [address.code, address.country]
    return [address.country]
