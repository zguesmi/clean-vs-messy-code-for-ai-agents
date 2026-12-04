"""Payment terms: when an invoice is due, and what early payment earns."""

from dataclasses import dataclass
from datetime import date, timedelta
from decimal import Decimal

from invoicing.core.dates import month_end
from invoicing.core.money import ZERO, to_non_negative
from invoicing.customers.customer import Customer, CustomerTier

# Days the customer has to pay, counted from the issue date.
PAYMENT_TERMS_DAYS = {
    CustomerTier.STANDARD: 30,
    CustomerTier.SILVER: 45,
    CustomerTier.GOLD: 60,
}


@dataclass(frozen=True)
class PaymentTerms:
    """Terms agreed for one invoice. They replace the terms of the customer's tier.

    net_days is the time to pay. With end_of_month, the days count from the
    end of the issue month instead of the issue date. Terms can also give a
    discount for early payment: discount_percent off the total when the
    invoice is paid within discount_days of the issue date. "2/10 net 30" is
    PaymentTerms(30, Decimal("2"), 10).
    """

    net_days: int
    discount_percent: Decimal = ZERO
    discount_days: int = 0
    end_of_month: bool = False

    def __post_init__(self) -> None:
        if isinstance(self.net_days, bool) or not isinstance(self.net_days, int) or self.net_days < 0:
            raise ValueError("net_days must be a whole number of 0 or more")
        percent = to_non_negative(self.discount_percent, "discount_percent")
        if percent > 100:
            raise ValueError("discount_percent must be at most 100")
        if isinstance(self.discount_days, bool) or not isinstance(self.discount_days, int) or self.discount_days < 0:
            raise ValueError("discount_days must be a whole number of 0 or more")
        if percent and not self.discount_days:
            raise ValueError("an early payment discount needs discount_days")
        if percent and self.discount_days > self.net_days:
            raise ValueError("the discount period must not be longer than the time to pay")
        object.__setattr__(self, "discount_percent", percent)

    @property
    def has_early_discount(self) -> bool:
        return self.discount_percent > 0

    def due_date(self, issue_date: date) -> date:
        """Return the day the invoice must be paid by."""
        start = month_end(issue_date) if self.end_of_month else issue_date
        return start + timedelta(days=self.net_days)

    def discount_deadline(self, issue_date: date) -> date | None:
        """Return the last day on which the early payment discount applies, or None without a discount."""
        if not self.has_early_discount:
            return None
        return issue_date + timedelta(days=self.discount_days)


def payment_terms_days(customer: Customer | None) -> int:
    """Return the days a customer has to pay. No customer gets standard terms."""
    tier = customer.tier if customer else CustomerTier.STANDARD
    return PAYMENT_TERMS_DAYS[tier]


def due_date(issue_date: date, customer: Customer | None, terms: PaymentTerms | None = None) -> date:
    """Return the day the invoice must be paid by.

    Agreed terms win. Without them it is the issue date plus the payment
    terms of the customer's tier.
    """
    if terms is not None:
        return terms.due_date(issue_date)
    return issue_date + timedelta(days=payment_terms_days(customer))
