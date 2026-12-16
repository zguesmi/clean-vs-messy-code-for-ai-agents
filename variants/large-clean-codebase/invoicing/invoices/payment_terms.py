"""Payment terms: when an invoice is due, and what early payment earns."""

import re
from dataclasses import dataclass
from datetime import date, timedelta
from decimal import Decimal

from invoicing.core.dates import month_end
from invoicing.core.money import HUNDRED, ZERO, to_non_negative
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


    def describe(self) -> str:
        """Return the terms in the form businesses write them: "net 30", "2/10 net 30" or "net 30 end of month"."""
        text = f"net {self.net_days}"
        if self.has_early_discount:
            text = f"{self.discount_percent.normalize():f}/{self.discount_days} {text}"
        return f"{text} end of month" if self.end_of_month else text

    @classmethod
    def parse(cls, text: str) -> "PaymentTerms":
        """Read terms written as "net 30", "2/10 net 30", "net 30 eom" or "2/10 net 30 end of month".

        Case and extra spaces do not matter.

        Raises:
            ValueError: If the text does not follow one of these forms.
        """
        cleaned = " ".join(text.lower().split())
        match = _TERMS_PATTERN.fullmatch(cleaned)
        if match is None:
            raise ValueError(f"not payment terms: {text!r}")
        percent, discount_days, net_days, eom = match.groups()
        return cls(
            int(net_days),
            Decimal(percent) if percent else ZERO,
            int(discount_days) if discount_days else 0,
            eom is not None,
        )

    def cost_of_skipping_discount(self) -> Decimal | None:
        """Return the yearly interest rate in percent that a customer pays by skipping the discount, to one decimal.

        With 2/10 net 30, skipping a 2 percent discount to pay 20 days later
        costs about 37.2 percent a year. None when the terms have no discount.
        """
        if not self.has_early_discount or self.net_days == self.discount_days:
            return None
        rate = self.discount_percent / (HUNDRED - self.discount_percent)
        periods_per_year = Decimal(365) / (self.net_days - self.discount_days)
        return (rate * periods_per_year * HUNDRED).quantize(Decimal("0.1"))


# The forms PaymentTerms.parse reads: an optional discount, the net days and an optional end of month.
_TERMS_PATTERN = re.compile(r"(?:(\d+(?:\.\d+)?)/(\d+) )?net (\d+)( eom| end of month)?")

# Terms that many businesses use, by the name they are known under.
PAYMENT_TERMS_PRESETS = {
    "due on receipt": PaymentTerms(0),
    "net 15": PaymentTerms(15),
    "net 30": PaymentTerms(30),
    "net 60": PaymentTerms(60),
    "2/10 net 30": PaymentTerms(30, Decimal("2"), 10),
    "net 30 eom": PaymentTerms(30, end_of_month=True),
}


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


def tier_terms(tier: CustomerTier) -> PaymentTerms:
    """Return the payment terms a customer tier gets, as agreed terms with no early payment discount."""
    return PaymentTerms(PAYMENT_TERMS_DAYS[tier])
