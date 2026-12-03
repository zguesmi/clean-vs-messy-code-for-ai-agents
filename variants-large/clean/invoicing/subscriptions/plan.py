"""Plans: what a subscription sells and how often it bills."""

from dataclasses import dataclass
from decimal import Decimal
from enum import Enum

from invoicing.core.money import to_non_negative
from invoicing.tax.category import TaxCategory


class BillingPeriod(Enum):
    """How often a plan bills. The value of each member is its length in months."""

    MONTHLY = 1
    YEARLY = 12

    @property
    def months(self) -> int:
        return self.value


@dataclass(frozen=True)
class Plan:
    """A plan a customer can subscribe to.

    price is the price of one billing period, before tax.
    """

    code: str
    name: str
    price: Decimal
    period: BillingPeriod = BillingPeriod.MONTHLY
    tax_category: TaxCategory = TaxCategory.STANDARD

    def __post_init__(self) -> None:
        code = self.code.strip().upper()
        name = self.name.strip()
        if not code:
            raise ValueError("code must not be empty")
        if not name:
            raise ValueError("name must not be empty")
        object.__setattr__(self, "code", code)
        object.__setattr__(self, "name", name)
        object.__setattr__(self, "price", to_non_negative(self.price, "price"))
