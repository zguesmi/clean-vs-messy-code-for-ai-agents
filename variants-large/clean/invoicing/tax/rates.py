"""Tax rates of one jurisdiction."""

from dataclasses import dataclass
from decimal import Decimal

from invoicing.core.money import ZERO, to_decimal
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

    @property
    def is_zero(self) -> bool:
        """True if neither rate charges any tax."""
        return self.standard == 0 and self.reduced == 0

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
