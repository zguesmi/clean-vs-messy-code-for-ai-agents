"""Tax rates of one jurisdiction."""

from dataclasses import dataclass
from decimal import Decimal

from invoicing.core.money import HUNDRED, ZERO, to_decimal
from invoicing.tax.category import TaxCategory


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

    @classmethod
    def from_percent(cls, standard: Decimal | int, reduced: Decimal | int) -> "TaxRates":
        """Make rates from percentages: from_percent(19, 7) is a standard rate of 0.19 and a reduced rate of 0.07."""
        return cls(to_decimal(standard, "standard") / HUNDRED, to_decimal(reduced, "reduced") / HUNDRED)

    @property
    def is_zero(self) -> bool:
        """True if neither rate charges any tax."""
        return self.standard == 0 and self.reduced == 0

    @property
    def spread(self) -> Decimal:
        """How far the reduced rate lies below the standard rate. Zero when the rates are equal."""
        return self.standard - self.reduced

    def with_standard(self, rate: Decimal) -> "TaxRates":
        """Return a copy with another standard rate."""
        return TaxRates(rate, self.reduced)

    def with_reduced(self, rate: Decimal) -> "TaxRates":
        """Return a copy with another reduced rate."""
        return TaxRates(self.standard, rate)

    def rate_for(self, category: TaxCategory) -> Decimal:
        """Return the rate that applies to goods of the given category."""
        if category is TaxCategory.STANDARD:
            return self.standard
        if category is TaxCategory.REDUCED:
            return self.reduced
        return ZERO

    def describe(self) -> str:
        """Return the rates as text: "standard 19%, reduced 7%"."""
        return f"standard {_percent_text(self.standard)}, reduced {_percent_text(self.reduced)}"

    def difference(self, other: "TaxRates") -> "TaxRates | None":
        """Return how the rates of other differ from these, as rates of the changes, or None when equal.

        Rates cannot be negative, so a rate that fell is shown as zero. Use
        it to tell people what a rate change will do.
        """
        if self == other:
            return None
        return TaxRates(max(other.standard - self.standard, ZERO), max(other.reduced - self.reduced, ZERO))


def _percent_text(rate: Decimal) -> str:
    return f"{(rate * HUNDRED).normalize():f}%"
