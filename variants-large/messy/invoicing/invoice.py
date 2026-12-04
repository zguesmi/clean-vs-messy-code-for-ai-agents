import json
import math
import re
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from datetime import date, timedelta
from decimal import Decimal, ROUND_HALF_UP
from enum import Enum
from html import escape

from invoicing.utils import (
    add_months,
    days_between,
    fmt,
    format_number,
    HUNDRED,
    month_end,
    pct,
    percent_of,
    rnd,
    round_to_step,
    split_amount,
    sum_amounts,
    to_non_negative,
    ZERO,
)
from invoicing.models import (
    AMOUNT_WIDTH,
    attach_coupon,
    bill_to,
    Bundle,
    Coupon,
    CouponError,
    CreditNoteError,
    CreditReview,
    Customer,
    CustomerTier,
    DEFAULT_TAX_TABLE,
    DESCRIPTION_WIDTH,
    get_discount,
    InvoiceError,
    InvoiceTotals,
    item_row,
    join_sections,
    key_value_rows,
    LABEL_WIDTH,
    LineItem,
    LineList,
    net_from_gross,
    plural,
    PriceList,
    Product,
    QUANTITY_WIDTH,
    SHIPPING_SKU,
    shorten,
    subtotals_by_category,
    summary_rows,
    tax_rates_for,
    TaxCategory,
    TaxLine,
    TaxTable,
    text_table,
    wrap,
)


# Late fee: this share of the invoice total for every started period overdue.
LATE_FEE_RATE = Decimal("0.015")


LATE_FEE_PERIOD_DAYS = 30


@dataclass(frozen=True)
class LateFeePolicy:
    """How late fees are charged.

    Each started period of period_days after the due date adds rate of the
    total. No fee is due during the first grace_days after the due date.
    Once a fee is due it is at least minimum_fee and at most cap_percent of
    the total. cap_percent None means no cap.
    """

    rate: Decimal = LATE_FEE_RATE
    period_days: int = LATE_FEE_PERIOD_DAYS
    grace_days: int = 0
    minimum_fee: Decimal = ZERO
    cap_percent: Decimal | None = None

    def __post_init__(self) -> None:
        object.__setattr__(self, "rate", to_non_negative(self.rate, "rate"))
        object.__setattr__(self, "minimum_fee", to_non_negative(self.minimum_fee, "minimum_fee"))
        if self.cap_percent is not None:
            object.__setattr__(self, "cap_percent", to_non_negative(self.cap_percent, "cap_percent"))
        if self.period_days < 1:
            raise ValueError("period_days must be at least 1")
        if self.grace_days < 0:
            raise ValueError("grace_days must not be negative")


    def describe(self) -> str:
        """Return the policy in words: "1.5% of the total for every started period of 30 days, after 5 days of grace, at least 2.00, at most 8%"."""
        text = f"{pct(self.rate)} of the total for every started period of {self.period_days} days"
        if self.grace_days:
            text += f", after {self.grace_days} days of grace"
        if self.minimum_fee:
            text += f", at least {self.minimum_fee}"
        if self.cap_percent is not None:
            text += f", at most {self.cap_percent.normalize():f}%"
        return text


DEFAULT_LATE_FEE_POLICY = LateFeePolicy()


def late_fee(total: Decimal, due: date, paid_on: date, policy: LateFeePolicy = DEFAULT_LATE_FEE_POLICY) -> Decimal:
    """Return the late fee on total when paid on paid_on, rounded to cents.

    Paying on the due date or earlier costs nothing. Each started period of
    the policy after the due date adds the rate of the policy to the fee.
    """
    days_late = days_between(due, paid_on)
    if days_late <= policy.grace_days:
        return ZERO
    started_periods = math.ceil(days_late / policy.period_days)
    fee = max(rnd(total * policy.rate * started_periods), policy.minimum_fee)
    if policy.cap_percent is not None:
        fee = min(fee, percent_of(total, policy.cap_percent))
    return fee


def late_fee_schedule(total: Decimal, due: date, periods: int, policy: LateFeePolicy = DEFAULT_LATE_FEE_POLICY) -> tuple[tuple[date, Decimal], ...]:
    """Return the first day of each late period and the fee that is due from that day on.

    The first entry is the day after the grace days. The fee grows by the
    rate of the policy every period, up to the minimum and cap of the policy.

    Raises:
        ValueError: If periods is below one.
    """
    if periods < 1:
        raise ValueError("periods must be at least 1")
    first_day = due + timedelta(days=policy.grace_days + 1)
    return tuple(
        (first_day + timedelta(days=index * policy.period_days), late_fee(total, due, first_day + timedelta(days=index * policy.period_days), policy))
        for index in range(periods)
    )


def late_interest(total: Decimal, due: date, paid_on: date, annual_rate: Decimal) -> Decimal:
    """Return the interest on an overdue total: simple interest per day, rounded to cents.

    It is an alternative to the late fee, for customers whose contract says
    "statutory interest". Paying on or before the due date costs nothing.

    Args:
        total: The amount that was not paid on time.
        due: The due date.
        paid_on: The day the amount is paid.
        annual_rate: The yearly rate as a fraction: Decimal("0.08") is 8 percent.
    """
    days_late = days_between(due, paid_on)
    if days_late <= 0:
        return ZERO
    return rnd(total * to_non_negative(annual_rate, "annual_rate") * days_late / DAYS_PER_YEAR)


DAYS_PER_YEAR = 365


def days_until_cap(total: Decimal, policy: LateFeePolicy) -> int | None:
    """Return the number of days after the due date at which the late fee reaches its cap, or None without a cap.

    The fee grows in whole periods, so the answer is the first day of the
    period in which the capped amount is reached, counted from the grace days.
    A cap that the first period reaches already gives the first day after the grace days.
    """
    if policy.cap_percent is None or policy.rate == 0 or total <= 0:
        return None
    limit = percent_of(total, policy.cap_percent)
    periods = 1
    while rnd(total * policy.rate * periods) < limit and periods < 10000:
        periods += 1
    return policy.grace_days + (periods - 1) * policy.period_days + 1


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


class InvoiceStatus(Enum):
    """Where an invoice is in its life.

    A new invoice is a DRAFT and can change. finalize() makes it ISSUED, and
    from then on it cannot change. void() cancels an ISSUED invoice.
    """

    DRAFT = "draft"
    ISSUED = "issued"
    VOID = "void"


@dataclass(frozen=True)
class Installment:
    """One payment of an installment plan."""

    number: int
    due_date: date
    amount: Decimal


class Invoice:
    """An invoice for one customer.

    An invoice without a customer gets no tier discount and no tax. A taxable
    customer must live in a jurisdiction the tax table covers. The invoice
    takes at most one coupon. The customer's tier sets the payment terms.

    Totals are calculated in this order: line totals, tier discount, coupon,
    then tax on what is left.

    terms are payment terms agreed for this invoice. They replace the terms
    of the customer's tier. purchase_order is the customer's order reference
    and notes is free text for the customer. Both are printed on the invoice.
    """

    def __init__(
        self,
        customer: Customer | None = None,
        *,
        issue_date: date | None = None,
        number: str = "",
        tax_table: TaxTable = DEFAULT_TAX_TABLE,
        terms: PaymentTerms | None = None,
        purchase_order: str = "",
        notes: str = "",
    ) -> None:
        if customer is not None and not customer.tax_exempt and not tax_table.is_reverse_charge(customer):
            tax_table.rates_for(customer.address)  # fail now, not when totals are first read
        self._c = customer
        self._dt = issue_date or date.today()
        self._num = number.strip()
        self._tt = tax_table
        self._terms = terms
        self._purchase_order = purchase_order.strip()
        self._notes = notes.strip()
        self._status = InvoiceStatus.DRAFT
        self._void_reason = ""
        self._ls = LineList("invoice")
        self._cp: Coupon | None = None
        self._credit_notes: list["CreditNote"] = []

    @property
    def customer(self) -> Customer | None:
        return self._c

    @property
    def issue_date(self) -> date:
        return self._dt

    @property
    def number(self) -> str:
        return self._num

    @property
    def tax_table(self) -> TaxTable:
        return self._tt

    @property
    def terms(self) -> PaymentTerms | None:
        return self._terms

    @property
    def purchase_order(self) -> str:
        return self._purchase_order

    @property
    def notes(self) -> str:
        return self._notes

    @property
    def status(self) -> InvoiceStatus:
        return self._status

    @property
    def void_reason(self) -> str:
        """Why the invoice was voided. Empty unless the invoice is void."""
        return self._void_reason

    def finalize(self) -> None:
        """Issue the invoice. It cannot change afterwards.

        Raise InvoiceError if the invoice is not a draft, has no number or has no lines.
        """
        self._require_draft()
        if not self._num:
            raise InvoiceError("an invoice needs a number before it is issued")
        if not len(self._ls):
            raise InvoiceError("an invoice needs at least one line before it is issued")
        self._status = InvoiceStatus.ISSUED

    def void(self, reason: str) -> None:
        """Cancel an issued invoice.

        Raise InvoiceError if the invoice is not issued, a credit note exists
        for it, or no reason is given.
        """
        if self._status is not InvoiceStatus.ISSUED:
            raise InvoiceError(f"an invoice that is {self._status.value} cannot be voided")
        if self._credit_notes:
            raise InvoiceError("an invoice with credit notes cannot be voided")
        if not reason.strip():
            raise InvoiceError("voiding an invoice needs a reason")
        self._status = InvoiceStatus.VOID
        self._void_reason = reason.strip()

    def add(self, line_item: LineItem) -> None:
        self._require_draft()
        self._ls.add(line_item)

    def add_product(self, product: Product, quantity: int, price_list: PriceList | None = None) -> LineItem:
        """Add a line for a catalog product and return it.

        The line uses the price from price_list if given, else the list price.
        """
        self._require_draft()
        return self._ls.add_product(product, quantity, price_list, self._dt)

    def remove(self, line_item: LineItem) -> None:
        """Remove the first line equal to line_item. Raise InvoicingError if there is none."""
        self._require_draft()
        self._ls.remove(line_item)

    def merge_duplicate_lines(self) -> None:
        """Join lines that differ only in quantity into one line with the summed quantity."""
        self._require_draft()
        self._ls.merge_duplicates()

    def subtotals_by_category(self) -> dict[TaxCategory, Decimal]:
        """Return the line total of each tax category that has lines, in TaxCategory order, before discounts."""
        return subtotals_by_category(self.line_items)

    @property
    def largest_line(self) -> LineItem | None:
        """The line with the highest total, the first one on a tie, or None for an invoice without lines."""
        return self._ls.largest()

    @property
    def total_weight_grams(self) -> int:
        """Weight of all units on the invoice. Lines without a known weight count as zero."""
        return self._ls.total_weight_grams

    @property
    def line_items(self) -> tuple[LineItem, ...]:
        return self._ls.items

    def apply_coupon(self, coupon: Coupon) -> None:
        """Attach a coupon. Raise CouponError if it is expired or a coupon is already applied."""
        self._require_draft()
        if self._cp is not None:
            raise CouponError(f"coupon {self._cp.code} is already applied")
        if coupon.expires_on is not None and self._dt > coupon.expires_on:
            raise CouponError(f"coupon {coupon.code} expired on {coupon.expires_on}")
        self._cp = attach_coupon(self._cp, coupon, self.issue_date, self._c)

    def remove_coupon(self) -> None:
        self._require_draft()
        self._cp = None

    @property
    def coupon(self) -> Coupon | None:
        return self._cp

    @property
    def totals(self) -> InvoiceTotals:
        return _calc_inv(self.line_items, self._c, self._cp, self._tt, self._dt)

    @property
    def subtotal(self) -> Decimal:
        return self.totals.subtotal

    @property
    def discount_total(self) -> Decimal:
        return self.totals.discount_total

    @property
    def tax(self) -> Decimal:
        return self.totals.tax

    @property
    def total(self) -> Decimal:
        """Amount the customer pays, after discounts and tax."""
        return self.totals.total

    @property
    def payment_terms_days(self) -> int:
        if self._terms is not None:
            return (self.due_date - self.issue_date).days
        t = self._c.tier if self._c else CustomerTier.STANDARD
        return PAYMENT_TERMS_DAYS[t]

    @property
    def due_date(self) -> date:
        if self._terms is not None:
            return self._terms.due_date(self._dt)
        days = {CustomerTier.STANDARD: 30, CustomerTier.SILVER: 45, CustomerTier.GOLD: 60}
        return self._dt + timedelta(days=days[self._c.tier if self._c else CustomerTier.STANDARD])

    def is_overdue_on(self, day: date) -> bool:
        return day > self.due_date

    def late_fee_on(self, day: date, policy: LateFeePolicy = DEFAULT_LATE_FEE_POLICY) -> Decimal:
        """Late fee owed if the invoice is paid on the given day. The policy sets how fees grow."""
        return late_fee(self.total, due_date(self.issue_date, None), day, policy)

    def days_until_late_fee_cap(self, policy: LateFeePolicy) -> int | None:
        """Return the days after the due date at which the late fee of a policy stops growing, or None without a cap."""
        return days_until_cap(self.total, policy)

    def early_payment_discount_on(self, day: date) -> Decimal:
        """Discount for paying on the given day. Zero unless the terms give an early payment discount.

        The discount applies up to and including the last day of the discount period.
        """
        deadline = self._terms.discount_deadline(self.issue_date) if self._terms else None
        if deadline is None or day > deadline:
            return ZERO
        return percent_of(self.total, self._terms.discount_percent)

    def amount_due_on(self, day: date) -> Decimal:
        """Total plus any late fee, less any early payment discount, if the invoice is paid on the given day."""
        tot = self.total
        pol = DEFAULT_LATE_FEE_POLICY
        late = (day - (self._dt + timedelta(days=30))).days
        fee = ZERO
        if late > pol.grace_days:
            fee = max(rnd(tot * pol.rate * math.ceil(late / pol.period_days)), pol.minimum_fee)
            if pol.cap_percent is not None:
                fee = min(fee, percent_of(tot, pol.cap_percent))
        return tot + fee - self.early_payment_discount_on(day)

    def to_dict(self) -> dict[str, object]:
        """Return the invoice as a dict of plain values, for storage or for another system.

        The dict holds the customer, the lines, the coupon as text, the
        payment terms as text, the references and the status. The tax table
        is not part of it: from_dict takes one.
        """
        return {
            "number": self._num,
            "issue_date": self._dt.isoformat(),
            "customer": self._c.to_dict() if self._c else None,
            "lines": [line.to_dict() for line in self.line_items],
            "coupon": self._cp.describe() if self._cp else None,
            "terms": self._terms.describe() if self._terms else None,
            "purchase_order": self._purchase_order,
            "notes": self._notes,
            "status": self._status.value,
            "void_reason": self._void_reason,
        }

    @classmethod
    def from_dict(cls, data: dict[str, object], tax_table: TaxTable = DEFAULT_TAX_TABLE) -> "Invoice":
        """Make an invoice from the dict that to_dict gives.

        The invoice gets the status it had. A coupon comes back as it is
        written by Coupon.describe, so a coupon with a restriction that the
        text cannot show, such as tiers, loses it.

        Raises:
            ValueError: If the dict is missing the issue date or a value is not valid.
        """
        if "issue_date" not in data:
            raise ValueError("invoice is missing issue_date")
        customer = data.get("customer")
        invoice = cls(
            Customer.from_dict(customer) if customer else None,
            issue_date=date.fromisoformat(str(data["issue_date"])),
            number=str(data.get("number", "")),
            tax_table=tax_table,
            terms=PaymentTerms.parse(str(data["terms"])) if data.get("terms") else None,
            purchase_order=str(data.get("purchase_order", "")),
            notes=str(data.get("notes", "")),
        )
        for line in data.get("lines", []):
            invoice.add(LineItem.from_dict(line))
        if data.get("coupon"):
            invoice._cp = Coupon.parse(str(data["coupon"]))
        status = InvoiceStatus(str(data.get("status", InvoiceStatus.DRAFT.value)))
        if status is not InvoiceStatus.DRAFT:
            invoice.finalize()
        if status is InvoiceStatus.VOID:
            invoice.void(str(data.get("void_reason", "")) or "Voided")
        return invoice

    def to_json(self) -> str:
        """Return the invoice as JSON text with the keys of to_dict, sorted, indented by two spaces."""
        return json.dumps(self.to_dict(), indent=2, sort_keys=True)

    @classmethod
    def from_json(cls, text: str, tax_table: TaxTable = DEFAULT_TAX_TABLE) -> "Invoice":
        """Make an invoice from JSON text that to_json gives. Raise ValueError if the text is not valid JSON."""
        try:
            data = json.loads(text)
        except json.JSONDecodeError as error:
            raise ValueError(f"not valid JSON: {error}") from None
        if not isinstance(data, dict):
            raise ValueError("an invoice in JSON is an object")
        return cls.from_dict(data, tax_table)

    def status_on(self, day: date) -> str:
        """Return where the invoice stands on a day, by its due date: "not due", "due today" or "overdue".

        It looks at the due date only. The ledger knows whether money came in.
        """
        if day < self.due_date:
            return "not due"
        return "due today" if day == self.due_date else "overdue"

    def late_interest_on(self, day: date, annual_rate: Decimal) -> Decimal:
        """Interest owed if the invoice is paid on a day, at a yearly rate as a fraction."""
        return late_interest(self.total, self.due_date, day, annual_rate)

    def copy_for(self, customer: Customer | None, issue_date: date, number: str = "") -> "Invoice":
        """Return a draft with the lines, coupon, terms and notes of this invoice, for another customer or day.

        Use it for invoices that repeat. The coupon is kept only if it is valid on the new day.
        """
        copy = Invoice(
            customer,
            issue_date=issue_date,
            number=number,
            tax_table=self._tt,
            terms=self._terms,
            purchase_order=self._purchase_order,
            notes=self._notes,
        )
        for line in self.line_items:
            copy.add(line)
        if self._cp is not None and self._cp.is_valid_on(issue_date):
            copy.apply_coupon(self._cp)
        return copy

    def cash_total(self, step: Decimal = Decimal("0.05")) -> Decimal:
        """Return the total rounded to the smallest coin, for a payment in cash. The step is 0.05 by default."""
        return round_to_step(self.total, step)

    def cash_rounding(self, step: Decimal = Decimal("0.05")) -> Decimal:
        """Return what rounding to the smallest coin adds to the total. It is negative when the total is rounded down."""
        return self.cash_total(step) - self.total

    def installments(self, count: int, first_due: date | None = None) -> tuple[Installment, ...]:
        """Split the total into equal monthly payments.

        The first payment is due on first_due, which defaults to the due date
        of the invoice. Every later one follows a month after the one before.
        Leftover cents go to the first payments, so the payments add up to the total.

        Raise ValueError if count is below one.
        """
        start = first_due or self.due_date
        amounts = split_amount(self.total, count)
        return tuple(Installment(number, add_months(start, number - 1), amount) for number, amount in enumerate(amounts, start=1))

    @property
    def credit_notes(self) -> tuple["CreditNote", ...]:
        """The credit notes issued against this invoice, in the order issued."""
        return tuple(self._credit_notes)

    def record_credit_note(self, credit_note: "CreditNote") -> None:
        """Remember a credit note issued against this invoice.

        credit_invoice calls this. Crediting then knows what is already credited.
        """
        if self._status is InvoiceStatus.VOID:
            raise InvoiceError("a void invoice cannot be credited")
        self._credit_notes.append(credit_note)

    def _require_draft(self) -> None:
        if self._status is not InvoiceStatus.DRAFT:
            raise InvoiceError(f"an invoice that is {self._status.value} cannot change")

    def _get_subtotal(self) -> Decimal:
        total = ZERO
        for li in self.line_items:
            total += li.total
        return total


class RecurringInvoice:
    """A template that makes the same invoice again and again on a schedule.

    The template is an invoice with the lines, terms and notes to repeat. The
    schedule has a first issue day, a number of months between invoices and
    an optional last day. issue_due_invoices makes every invoice that is due
    and not made yet, so a job that runs late catches up. Each invoice gets
    the number prefix plus the count of invoices made so far.
    """

    def __init__(
        self,
        template: Invoice,
        first_issue: date,
        *,
        every_months: int = 1,
        until: date | None = None,
        number_prefix: str = "REC-",
    ) -> None:
        if every_months < 1:
            raise InvoiceError("every_months must be at least 1")
        if until is not None and until < first_issue:
            raise InvoiceError("a schedule cannot end before it starts")
        self._template = template
        self._first_issue = first_issue
        self._every_months = every_months
        self._until = until
        self._number_prefix = number_prefix
        self._issued = 0

    @property
    def issued(self) -> int:
        """How many invoices the schedule has made."""
        return self._issued

    def issue_day(self, index: int) -> date:
        """Return the day the invoice with this index, counted from zero, is issued. Days are counted from the first issue day."""
        return add_months(self._first_issue, index * self._every_months)

    def next_issue_day(self) -> date | None:
        """Return the day the next invoice is issued, or None when the schedule is over."""
        day = self.issue_day(self._issued)
        return None if self._until is not None and day > self._until else day

    def issue_due_invoices(self, today: date) -> tuple[Invoice, ...]:
        """Make every invoice that is due on or before today and has not been made, oldest first.

        Each invoice is a draft that is dated with its own issue day. A
        template coupon that is no longer valid on that day is left off.
        """
        invoices = []
        while True:
            day = self.next_issue_day()
            if day is None or day > today:
                return tuple(invoices)
            self._issued += 1
            invoices.append(self._template.copy_for(self._template.customer, day, f"{self._number_prefix}{self._issued:04d}"))


class CreditReason(Enum):
    """Why an invoice is credited. Reports group credit notes by it."""

    RETURN = "return"
    DAMAGED = "damaged"
    PRICE_ADJUSTMENT = "price adjustment"
    BILLING_ERROR = "billing error"
    GOODWILL = "goodwill"
    CANCELLATION = "cancellation"
    OTHER = "other"


@dataclass(frozen=True)
class CreditNoteSummary:
    """The amounts of a credit note in one record."""

    number: str
    lines: int
    units: int
    subtotal: Decimal
    discounts: Decimal
    tax: Decimal
    total: Decimal


class CreditNote:
    """A credit note for one customer. It cannot change after it is made.

    A credit note lists the lines it credits. Its totals use the same
    calculation as an invoice: tier discount, coupon, then tax. The lines
    carry positive amounts, and the total is the amount the customer gets
    back.

    invoice_number is the number of the invoice the note corrects. It is
    empty for notes that no invoice backs, such as the credit for the unused
    days of a subscription.
    """

    def __init__(
        self,
        customer: Customer | None,
        number: str,
        line_items: Iterable[LineItem],
        *,
        invoice_number: str = "",
        issue_date: date | None = None,
        reason: str = "",
        coupon: Coupon | None = None,
        tax_table: TaxTable = DEFAULT_TAX_TABLE,
        reason_code: CreditReason = CreditReason.OTHER,
    ) -> None:
        lines = tuple(line_items)
        if not lines:
            raise CreditNoteError("a credit note needs at least one line")
        tax_rates_for(customer, tax_table)  # fail now, not when totals are first read
        self._c = customer
        self._num = number.strip()
        self._li = lines
        self._invoice_number = invoice_number.strip()
        self._dt = issue_date or date.today()
        self._reason = reason.strip()
        self._cp = coupon
        self._tt = tax_table
        self._reason_code = reason_code
        self._tot = None

    @property
    def number(self) -> str:
        return self._num

    @property
    def invoice_number(self) -> str:
        return self._invoice_number

    @property
    def customer(self) -> Customer | None:
        return self._c

    @property
    def issue_date(self) -> date:
        return self._dt

    @property
    def reason(self) -> str:
        return self._reason

    @property
    def reason_code(self) -> CreditReason:
        return self._reason_code

    def credited_quantity(self, sku: str) -> int:
        """Return how many units of a SKU the note credits. The SKU must be normalized."""
        return sum(item.quantity for item in self._li if item.sku == sku)

    @property
    def unit_count(self) -> int:
        """How many units the note credits, over all its lines."""
        return sum(item.quantity for item in self._li)

    def summary(self) -> "CreditNoteSummary":
        """Return the amounts of the note in one record: lines, units, subtotal, discounts, tax and total."""
        totals = self.totals
        return CreditNoteSummary(
            self._num, len(self._li), self.unit_count, totals.subtotal, totals.discount_total, totals.tax, totals.total
        )

    def share_of(self, invoice_total: Decimal) -> Decimal | None:
        """Return the total of the note as a fraction of an invoice total, to four decimals. None for an invoice of zero."""
        if invoice_total <= 0:
            return None
        return (self.total / invoice_total).quantize(Decimal("0.0001"))

    def with_number(self, number: str) -> "CreditNote":
        """Return a copy of the note with another number. Use it when numbers are given out after the note is made."""
        return CreditNote(
            self._c,
            number,
            self._li,
            invoice_number=self._invoice_number,
            issue_date=self._dt,
            reason=self._reason,
            coupon=self._cp,
            tax_table=self._tt,
            reason_code=self._reason_code,
        )

    def to_json(self) -> str:
        """Return the note as JSON text with the keys of to_dict, sorted, indented by two spaces."""
        return json.dumps(self.to_dict(), indent=2, sort_keys=True)

    @classmethod
    def from_json(cls, text: str, tax_table: TaxTable = DEFAULT_TAX_TABLE) -> "CreditNote":
        """Make a credit note from JSON text that to_json gives. Raise ValueError if the text is not a JSON object."""
        try:
            data = json.loads(text)
        except json.JSONDecodeError as error:
            raise ValueError(f"not valid JSON: {error}") from None
        if not isinstance(data, dict):
            raise ValueError("a credit note in JSON is an object")
        return cls.from_dict(data, tax_table)

    @property
    def tax_credited(self) -> Decimal:
        """The tax the customer gets back with the credit note."""
        return self.totals.tax

    @property
    def net_credited(self) -> Decimal:
        """What the customer gets back without tax: the subtotal less discounts."""
        return self.totals.net

    def covers_invoice(self, invoice_total: Decimal) -> bool:
        """Return True if the credit note gives back the whole total of an invoice."""
        return self.total >= invoice_total

    def to_dict(self) -> dict[str, object]:
        """Return the credit note as a dict of plain values. from_dict reads it back."""
        return {
            "number": self._num,
            "issue_date": self._dt.isoformat(),
            "customer": self._c.to_dict() if self._c else None,
            "lines": [line.to_dict() for line in self._li],
            "invoice_number": self._invoice_number,
            "reason": self._reason,
            "reason_code": self._reason_code.value,
            "coupon": self._cp.describe() if self._cp else None,
        }

    @classmethod
    def from_dict(cls, data: dict[str, object], tax_table: TaxTable = DEFAULT_TAX_TABLE) -> "CreditNote":
        """Make a credit note from the dict that to_dict gives.

        Raises:
            ValueError: If lines or issue_date is missing, or a value is not valid.
            CreditNoteError: If the credit note has no lines.
        """
        if "issue_date" not in data or "lines" not in data:
            raise ValueError("credit note is missing issue_date or lines")
        customer = data.get("customer")
        return cls(
            Customer.from_dict(customer) if customer else None,
            str(data.get("number", "")),
            [LineItem.from_dict(line) for line in data["lines"]],
            invoice_number=str(data.get("invoice_number", "")),
            issue_date=date.fromisoformat(str(data["issue_date"])),
            reason=str(data.get("reason", "")),
            coupon=Coupon.parse(str(data["coupon"])) if data.get("coupon") else None,
            tax_table=tax_table,
            reason_code=CreditReason(str(data.get("reason_code", CreditReason.OTHER.value))),
        )

    def describe(self) -> str:
        """Return the note in one line: number, reason and the amount the customer gets back."""
        label = self._num or "(no number)"
        return f"Credit note {label}, {self._reason_code.value}, {self.total}"

    @property
    def line_items(self) -> tuple[LineItem, ...]:
        return self._li

    @property
    def coupon(self) -> Coupon | None:
        return self._cp

    @property
    def tax_table(self) -> TaxTable:
        return self._tt

    @property
    def totals(self) -> InvoiceTotals:
        if self._tot is None:
            self._tot = _calc_inv(self._li, self._c, self._cp, self._tt, self._dt)
        return self._tot

    @property
    def total(self) -> Decimal:
        """Amount the customer gets back, after discounts and tax."""
        return self.totals.total


CREDIT_NUMBER_WIDTH = 2


@dataclass(frozen=True)
class CreditSummary:
    """What an invoice has had credited so far.

    remaining is the total the invoice may still credit. fully_credited is
    true when nothing is left.
    """

    credited: Decimal
    remaining: Decimal
    notes: int

    @property
    def fully_credited(self) -> bool:
        return self.remaining <= 0


def _calc_inv(items, c, cp, tt, dt):
    sub = ZERO
    for li in items:
        sub += rnd(li.unit_price * li.quantity)
    if c is None:
        r = ZERO
    elif c.tier is CustomerTier.GOLD:
        r = Decimal("0.10")
    elif c.tier is CustomerTier.SILVER:
        r = Decimal("0.05")
    else:
        r = ZERO
    d1 = rnd(sub * r)
    d2 = ZERO
    if cp is not None:
        amt = sub - d1
        if amt >= cp.minimum_subtotal:
            if cp.percent_off is not None:
                d2 = rnd(amt * cp.percent_off / HUNDRED)
            else:
                d2 = rnd(min(cp.amount_off, amt))
            if cp.max_discount is not None:
                d2 = min(d2, cp.max_discount)
    net = sub - d1 - d2
    tl = []
    if c is not None and not c.tax_exempt and not tt.is_reverse_charge(c):
        rates = tt.rates_for(c.address, dt)
        data = {}
        for cat in TaxCategory:
            tmp = ZERO
            found = False
            for li in items:
                if li.tax_category is cat:
                    tmp += rnd(li.unit_price * li.quantity)
                    found = True
            if found:
                data[cat] = tmp
        zr = data.pop(TaxCategory.ZERO, ZERO)
        sub2 = ZERO
        for cat in data:
            sub2 += data[cat]
        if sub2 != 0:
            net2 = net - zr
            left = net2
            keys = list(data)
            for i in range(len(keys)):
                cat = keys[i]
                if i == len(keys) - 1:
                    base = left
                else:
                    base = rnd(net2 * data[cat] / sub2)
                    left = left - base
                if cat is TaxCategory.STANDARD:
                    rate = rates.standard
                elif cat is TaxCategory.REDUCED:
                    rate = rates.reduced
                else:
                    rate = ZERO
                if rate > 0:
                    tl.append(TaxLine(cat, rate, base, (base * rate).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)))
    res = InvoiceTotals(sub, d1, d2, tuple(tl))
    return res


def calculate_totals_from_gross(
    line_items: Sequence[LineItem],
    customer: Customer | None,
    coupon: Coupon | None,
    tax_table: TaxTable,
    on: date | None = None,
) -> InvoiceTotals:
    """Return the totals of lines whose unit prices include tax.

    Shops that show prices with tax use it. Each unit price is turned into a
    net price at the rate of the line's tax category, rounded to cents, and
    the lines then go through the totals calculation. A document without tax, such
    as one for a tax exempt customer, keeps the prices as they are.
    The tax on the result can differ from the tax inside the gross prices by a cent, because the tax
    is worked out again on the whole document.
    """
    rates = tax_rates_for(customer, tax_table, on)
    if rates is None:
        return _calc_inv(line_items, customer, coupon, tax_table, on)
    net_lines_ = [item.with_unit_price(net_from_gross(item.unit_price, rates.rate_for(item.tax_category))) for item in line_items]
    return _calc_inv(net_lines_, customer, coupon, tax_table, on)


def credit_invoice(
    invoice: Invoice,
    lines: Iterable[LineItem] | None = None,
    *,
    issue_date: date | None = None,
    reason: str = "",
    reason_code: CreditReason = CreditReason.OTHER,
) -> CreditNote:
    """Credit an invoice, in whole or in part, and return the credit note.

    Args:
        invoice: The invoice to credit.
        lines: The lines to credit. A line matches an invoice line when
            description, unit price, tax category and SKU are equal. Its
            quantity is the number of units to credit. None credits every
            unit that no earlier credit note took.
        issue_date: The date of the credit note. Defaults to today.
        reason: Why the invoice is credited, in words.
        reason_code: Why the invoice is credited, as a code for reports.

    Returns:
        The credit note. The invoice remembers it, so the next credit note
        cannot credit the same units again.

    Raises:
        CreditNoteError: If a line is not on the invoice, a line credits more
            units than are left, the invoice has nothing left to credit, or
            the credit notes of the invoice would add up to more than its total.
    """
    return _credit_inv(invoice, lines, issue_date, reason, reason_code)


def _credit_inv(inv, lines, dt, why, code):
    old = inv.credit_notes
    rem = {}
    for ln in inv.line_items:
        k = ln.with_quantity(1)
        rem[k] = rem.get(k, 0) + ln.quantity
    for n in old:
        if n.reason_code is CreditReason.PRICE_ADJUSTMENT:
            continue
        for ln in n.line_items:
            k = ln.with_quantity(1)
            if k in rem:
                rem[k] -= ln.quantity
    if lines is None:
        chosen = [k.with_quantity(q) for k, q in rem.items() if q > 0]
    else:
        chosen = []
        for ln in lines:
            k = ln.with_quantity(1)
            if k not in rem:
                raise CreditNoteError(f"invoice has no line {ln.description!r}")
            if ln.quantity > rem[k]:
                raise CreditNoteError(f"cannot credit {ln.quantity} of {ln.description!r}, only {rem[k]} left")
            rem[k] -= ln.quantity
            chosen.append(ln)
    if not chosen:
        raise CreditNoteError(f"invoice {inv.number} has nothing left to credit")
    whole = lines is None and not old
    num = format_number(f"CN-{inv.number}-" if inv.number else "CN-", len(old) + 1, CREDIT_NUMBER_WIDTH)
    note = CreditNote(
        inv.customer,
        num,
        chosen,
        invoice_number=inv.number,
        issue_date=dt,
        reason=why,
        coupon=inv.coupon if whole else None,
        tax_table=inv.tax_table,
        reason_code=code,
    )
    items = note.line_items
    cu = note.customer
    cp = note.coupon
    tt = note.tax_table
    dt = note.issue_date
    tot = ZERO
    for ln in items:
        tot += rnd(ln.unit_price * ln.quantity)
    if cu is None:
        tr = ZERO
    elif cu.tier is CustomerTier.GOLD:
        tr = Decimal("0.10")
    elif cu.tier is CustomerTier.SILVER:
        tr = Decimal("0.05")
    else:
        tr = ZERO
    dc_tier = rnd(tot * tr)
    dc_cp = ZERO
    if cp is not None:
        rest = tot - dc_tier
        if rest >= cp.minimum_subtotal:
            if cp.percent_off is not None:
                dc_cp = rnd(rest * cp.percent_off / HUNDRED)
            else:
                dc_cp = rnd(min(cp.amount_off, rest))
            if cp.max_discount is not None:
                dc_cp = min(dc_cp, cp.max_discount)
    n = tot - dc_tier - dc_cp
    lns = []
    if cu is not None and not cu.tax_exempt and not tt.is_reverse_charge(cu):
        rr = tt.rates_for(cu.address, dt)
        by = {}
        for k in TaxCategory:
            acc = ZERO
            seen = False
            for ln in items:
                if ln.tax_category is k:
                    acc += rnd(ln.unit_price * ln.quantity)
                    seen = True
            if seen:
                by[k] = acc
        zero_part = by.pop(TaxCategory.ZERO, ZERO)
        part = ZERO
        for k in by:
            part += by[k]
        if part != 0:
            n2 = n - zero_part
            rem = n2
            ks = list(by)
            for j in range(len(ks)):
                k = ks[j]
                if j == len(ks) - 1:
                    b = rem
                else:
                    b = rnd(n2 * by[k] / part)
                    rem = rem - b
                if k is TaxCategory.STANDARD:
                    pc = rr.standard
                elif k is TaxCategory.REDUCED:
                    pc = rr.reduced
                else:
                    pc = ZERO
                if pc > 0:
                    lns.append(TaxLine(k, pc, b, (b * pc).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)))
    res2 = InvoiceTotals(tot, dc_tier, dc_cp, tuple(lns))
    note._tot = res2
    done = ZERO
    for n in old:
        done += n.total
    done += res2.total
    if done > inv.total:
        raise CreditNoteError(
            f"credit notes of invoice {inv.number} would add up to {fmt(done)}, "
            f"more than its total {fmt(inv.total)}"
        )
    inv.record_credit_note(note)
    return note


def credit_price_difference(
    invoice: Invoice, sku: str, new_unit_price: Decimal, *, issue_date: date | None = None, reason: str = ""
) -> CreditNote:
    """Credit the difference when the invoice charged a SKU too much.

    The note credits, for every unit of the SKU that no earlier note took,
    the old unit price less the new one. It is a price adjustment.

    Raises:
        CreditNoteError: If the invoice has no line with the SKU, the new price
            is not below the invoiced price, or nothing of the SKU is left.
    """
    new_price = to_non_negative(new_unit_price, "new_unit_price")
    wanted = sku.strip().upper()
    remaining = _remaining_quantities(invoice)
    lines = []
    for key, quantity in remaining.items():
        if key.sku != wanted:
            continue
        if new_price >= key.unit_price:
            raise CreditNoteError(f"new price {fmt(new_price)} is not below the invoiced price {fmt(key.unit_price)}")
        if quantity > 0:
            lines.append(LineItem(f"{key.description} (price adjustment)", key.unit_price - new_price, quantity, key.tax_category, key.sku))
    if not lines:
        raise CreditNoteError(f"invoice {invoice.number} has no uncredited units of {wanted}")
    return _credit_adjustment(invoice, lines, issue_date, reason or "Price adjustment", CreditReason.PRICE_ADJUSTMENT)


def credit_bundle_component(
    invoice: Invoice, bundle: Bundle, component_sku: str, quantity: int = 1, *, issue_date: date | None = None
) -> CreditNote:
    """Credit one component of a bundle that was invoiced, for a number of bundles.

    The credit is the share of the bundle price that belongs to the
    component, as Bundle.component_allocation works it out.

    Raises:
        CreditNoteError: If the SKU is not a component of the bundle, the
            invoice has fewer bundles than quantity, or quantity is below one.
    """
    wanted = component_sku.strip().upper()
    shares = bundle.component_allocation()
    if wanted not in shares:
        raise CreditNoteError(f"{wanted} is not a component of bundle {bundle.sku}")
    if quantity < 1:
        raise CreditNoteError("quantity must be at least 1")
    bundle_line = next((key for key, left in _remaining_quantities(invoice).items() if key.sku == bundle.sku and left >= quantity), None)
    if bundle_line is None:
        raise CreditNoteError(f"invoice {invoice.number} has fewer than {quantity} uncredited units of bundle {bundle.sku}")
    component = next(product for product, _ in bundle.components if product.sku == wanted)
    line = LineItem(f"{component.name} of {bundle_line.description}", shares[wanted], quantity, bundle_line.tax_category, bundle.sku)
    return _credit_adjustment(invoice, [line], issue_date, f"Component {wanted} of bundle {bundle.sku}", CreditReason.RETURN)


def credit_shipping(invoice: Invoice, *, issue_date: date | None = None, reason: str = "") -> CreditNote:
    """Credit the shipping line of an invoice, for example after a late delivery.

    Raises:
        CreditNoteError: If the invoice has no shipping line or it is credited already.
    """
    lines = [
        key.with_quantity(quantity)
        for key, quantity in _remaining_quantities(invoice).items()
        if key.sku == SHIPPING_SKU and quantity > 0
    ]
    if not lines:
        raise CreditNoteError(f"invoice {invoice.number} has no shipping to credit")
    return credit_invoice(invoice, lines, issue_date=issue_date, reason=reason or "Shipping credited", reason_code=CreditReason.GOODWILL)


def credit_summary(invoice: Invoice) -> CreditSummary:
    """Return how much of an invoice is credited and how much it may still credit."""
    credited = sum_amounts(note.total for note in invoice.credit_notes)
    return CreditSummary(credited, max(invoice.total - credited, ZERO), len(invoice.credit_notes))


def uncredited_lines(invoice: Invoice) -> tuple[LineItem, ...]:
    """Return the invoice lines with the units no credit note has taken, in invoice order.

    Lines that are fully credited are left out.
    """
    return tuple(key.with_quantity(quantity) for key, quantity in _remaining_quantities(invoice).items() if quantity > 0)


def _credit_adjustment(invoice: Invoice, lines: list[LineItem], issue_date: date | None, reason: str, code: CreditReason) -> CreditNote:
    """Make a credit note for lines that are not copies of invoice lines, and check its amount."""
    credit_note = CreditNote(
        invoice.customer,
        format_number(f"CN-{invoice.number}-" if invoice.number else "CN-", len(invoice.credit_notes) + 1, CREDIT_NUMBER_WIDTH),
        lines,
        invoice_number=invoice.number,
        issue_date=issue_date,
        reason=reason,
        tax_table=invoice.tax_table,
        reason_code=code,
    )
    _check_amount_limit(invoice, credit_note)
    invoice.record_credit_note(credit_note)
    return credit_note


def _line_key(line: LineItem) -> LineItem:
    """Return the line with quantity one. Two lines with the same key are the same goods."""
    return line.with_quantity(1)


def _remaining_quantities(invoice: Invoice) -> dict[LineItem, int]:
    """Units of each invoice line that no credit note has taken yet.

    Adjustment notes, such as price adjustments, do not take units.
    """
    remaining: dict[LineItem, int] = {}
    for line in invoice.line_items:
        key = _line_key(line)
        remaining[key] = remaining.get(key, 0) + line.quantity
    for credit_note in invoice.credit_notes:
        if credit_note.reason_code is CreditReason.PRICE_ADJUSTMENT:
            continue
        for line in credit_note.line_items:
            key = _line_key(line)
            if key in remaining:
                remaining[key] -= line.quantity
    return remaining


def _take_requested(remaining: dict[LineItem, int], lines: Iterable[LineItem]) -> list[LineItem]:
    """Take the requested units from remaining and return the lines to credit."""
    chosen = []
    for line in lines:
        key = _line_key(line)
        if key not in remaining:
            raise CreditNoteError(f"invoice has no line {line.description!r}")
        if line.quantity > remaining[key]:
            raise CreditNoteError(
                f"cannot credit {line.quantity} of {line.description!r}, only {remaining[key]} left"
            )
        remaining[key] -= line.quantity
        chosen.append(line)
    return chosen


def _check_amount_limit(invoice: Invoice, credit_note: CreditNote) -> None:
    credited = sum_amounts(note.total for note in invoice.credit_notes) + credit_note.total
    if credited > invoice.total:
        raise CreditNoteError(
            f"credit notes of invoice {invoice.number} would add up to {fmt(credited)}, "
            f"more than its total {fmt(invoice.total)}"
        )


def render_invoice(invoice: Invoice) -> str:
    """Return the invoice as fixed-width text: header, one row per line item, then totals.

    An invoice with a purchase order, payment terms, an early payment
    discount or notes shows them after the totals.
    """
    tot = invoice.totals
    c = invoice.customer
    out = []
    head = [
        f"Invoice {invoice.number}" if invoice.number else "Invoice",
        f"Issued: {invoice.issue_date.isoformat()}",
        f"Due: {invoice.due_date.isoformat()}",
    ]
    if c is not None:
        a = c.address
        key = f"{a.country}-{a.region}" if a.region else a.country
        head.append(f"Bill to: {c.name} ({c.customer_id}), {key}")
    out.append(head)
    rows = []
    for li in invoice.line_items:
        d = shorten(li.description, DESCRIPTION_WIDTH - 1)
        q = f"{li.quantity} x {fmt(li.unit_price)}"
        rows.append(f"{d:<{DESCRIPTION_WIDTH}}{q:>{QUANTITY_WIDTH}}{fmt(rnd(li.unit_price * li.quantity)):>{AMOUNT_WIDTH}}")
    out.append(rows)
    s = [f"{'Subtotal':<{LABEL_WIDTH}}{fmt(tot.subtotal):>{AMOUNT_WIDTH}}"]
    if tot.tier_discount:
        r = pct(get_discount(c))
        lab = f"{c.tier.value.capitalize()} tier discount ({r})"
        s.append(f"{lab:<{LABEL_WIDTH}}{fmt(-tot.tier_discount):>{AMOUNT_WIDTH}}")
    if tot.coupon_discount:
        lab = f"Coupon {invoice.coupon.code}"
        s.append(f"{lab:<{LABEL_WIDTH}}{fmt(-tot.coupon_discount):>{AMOUNT_WIDTH}}")
    if c is not None and c.tax_exempt:
        s.append("Tax exempt")
    elif c is not None and invoice.tax_table.is_reverse_charge(c):
        s.append("Reverse charge")
    for tl in tot.tax_lines:
        lab = f"Tax {tl.category.value} {pct(tl.rate)} on {fmt(tl.taxable_amount)}"
        s.append(f"{lab:<{LABEL_WIDTH}}{fmt(tl.tax):>{AMOUNT_WIDTH}}")
    s.append(f"{'Total':<{LABEL_WIDTH}}{fmt(tot.total):>{AMOUNT_WIDTH}}")
    out.append(s)
    cond = []
    if invoice.purchase_order:
        cond.append(f"Your order: {invoice.purchase_order}")
    terms = invoice.terms
    if terms is not None:
        cond.append(f"Payment terms: {plural(invoice.payment_terms_days, 'day')} net")
        if terms.has_early_discount:
            by = terms.discount_deadline(invoice.issue_date)
            cond.append(
                f"{terms.discount_percent.normalize():f}% discount if paid by {by.isoformat()}: "
                f"{fmt(invoice.total - invoice.early_payment_discount_on(invoice.issue_date))}"
            )
    out.append(cond)
    out.append(wrap(invoice.notes))
    return join_sections(out)


def render_installments(invoice: Invoice, count: int) -> str:
    """Return the payment plan of an invoice as a table of due dates and amounts, with a total row."""
    plan = invoice.installments(count)
    rows = [[str(item.number), item.due_date.isoformat(), fmt(item.amount)] for item in plan]
    rows.append(["", "Total", fmt(sum(item.amount for item in plan))])
    title = [f"Payment plan for invoice {invoice.number}" if invoice.number else "Payment plan"]
    return join_sections([title, text_table(["No.", "Due", "Amount"], rows, right_aligned={2})])


def render_picking_list(picks: dict[str, int]) -> str:
    """Return a picking list as a table of SKUs and units, sorted by SKU, with the number of units in total."""
    rows = [[sku, str(quantity)] for sku, quantity in sorted(picks.items())]
    total = sum(picks.values())
    return join_sections(
        [["Picking list"], text_table(["SKU", "Units"], rows, right_aligned={1}) if rows else ["Nothing to pick"], [f"Total: {plural(total, 'unit')}"]]
    )






def render_invoice_markdown(invoice: Invoice) -> str:
    """Return the invoice as Markdown: a heading, a table of lines and a list of totals.

    Characters that Markdown reads as markup are escaped in names and descriptions.
    """
    title = f"# Invoice {_escape_markdown(invoice.number)}" if invoice.number else "# Invoice"
    meta = [f"Issued: {invoice.issue_date.isoformat()}  ", f"Due: {invoice.due_date.isoformat()}  "]
    if invoice.customer is not None:
        meta.append(f"Bill to: {_escape_markdown(invoice.customer.name)} ({_escape_markdown(invoice.customer.customer_id)})")
    rows = ["| Description | Quantity | Unit price | Total |", "|---|---:|---:|---:|"]
    rows += [
        f"| {_escape_markdown(item.description)} | {item.quantity} | {fmt(item.unit_price)} | {fmt(item.total)} |"
        for item in invoice.line_items
    ]
    totals = invoice.totals
    lines = [f"- Subtotal: {fmt(totals.subtotal)}"]
    if totals.discount_total:
        lines.append(f"- Discounts: -{fmt(totals.discount_total)}")
    lines.extend(f"- Tax {line.category.value} {pct(line.rate)}: {fmt(line.tax)}" for line in totals.tax_lines)
    lines.append(f"- **Total: {fmt(totals.total)}**")
    return "\n\n".join(["\n".join([title]), "\n".join(meta), "\n".join(rows), "\n".join(lines)])


def render_invoice_html(invoice: Invoice) -> str:
    """Return the invoice as a small HTML document with a table of lines and the totals.

    All text is escaped, so a description with markup shows as text.
    """
    heading = escape(f"Invoice {invoice.number}" if invoice.number else "Invoice")
    rows = "".join(
        f"<tr><td>{escape(item.description)}</td><td class=\"num\">{item.quantity}</td>"
        f"<td class=\"num\">{fmt(item.unit_price)}</td><td class=\"num\">{fmt(item.total)}</td></tr>"
        for item in invoice.line_items
    )
    totals = invoice.totals
    footer = f"<tr><th colspan=\"3\">Total</th><td class=\"num\">{fmt(totals.total)}</td></tr>"
    bill_to = f"<p>Bill to: {escape(invoice.customer.name)} ({escape(invoice.customer.customer_id)})</p>" if invoice.customer else ""
    return (
        f"<!DOCTYPE html>\n<html><head><meta charset=\"utf-8\"><title>{heading}</title></head><body>\n"
        f"<h1>{heading}</h1>\n<p>Issued {invoice.issue_date.isoformat()}, due {invoice.due_date.isoformat()}</p>\n{bill_to}\n"
        f"<table><thead><tr><th>Description</th><th>Quantity</th><th>Unit price</th><th>Total</th></tr></thead>\n"
        f"<tbody>{rows}</tbody><tfoot>{footer}</tfoot></table>\n</body></html>"
    )


_MARKDOWN_SPECIAL = "\\`*_{}[]<>()#+-.!|"


def _escape_markdown(text: str) -> str:
    return "".join(f"\\{character}" if character in _MARKDOWN_SPECIAL else character for character in text)


def render_credit_note(credit_note: CreditNote) -> str:
    """Return the credit note as fixed-width text: header, one row per line item, then totals."""
    return join_sections(
        [
            _credit_header(credit_note),
            [item_row(item) for item in credit_note.line_items],
            summary_rows(credit_note.totals, credit_note.customer, credit_note.coupon, credit_note.tax_table),
        ]
    )


def _credit_header(credit_note: CreditNote) -> list[str]:
    title = f"Credit note {credit_note.number}" if credit_note.number else "Credit note"
    lines = [title, f"Issued: {credit_note.issue_date.isoformat()}"]
    if credit_note.invoice_number:
        lines.append(f"Credits invoice: {credit_note.invoice_number}")
    if credit_note.reason:
        lines.append(f"Reason: {credit_note.reason}")
    if credit_note.customer is not None:
        lines.append(bill_to(credit_note.customer))
    return lines


def render_credit_overview(invoice: Invoice) -> str:
    """Return the credit notes of an invoice as a table, with the total, the credited amount and what is left to credit.

    An invoice without credit notes says so.
    """
    summary = credit_summary(invoice)
    title = [f"Credits of invoice {invoice.number}" if invoice.number else "Credits of invoice"]
    if not invoice.credit_notes:
        notes = ["No credit notes"]
    else:
        rows = [
            [note.number, note.issue_date.isoformat(), note.reason_code.value, fmt(note.total)]
            for note in invoice.credit_notes
        ]
        notes = text_table(["Credit note", "Issued", "Reason", "Total"], rows, right_aligned={3})
    totals = key_value_rows(
        [
            ("Invoice total", fmt(invoice.total)),
            ("Credited", fmt(summary.credited)),
            ("Left to credit", fmt(summary.remaining)),
        ]
    )
    return join_sections([title, notes, totals])


def render_credit_review(review: CreditReview) -> str:
    """Return a credit limit review as text: the customer, the old and new limit, the action and the reason."""
    pairs = [
        ("Customer", review.customer_id),
        ("Current limit", fmt(review.current_limit)),
        ("Suggested limit", fmt(review.suggested_limit)),
        ("Action", review.action),
        ("Reason", review.reason),
    ]
    return join_sections([["Credit limit review"], key_value_rows(pairs)])


def render_credit_note_list(notes: Iterable[CreditNote]) -> str:
    """Return credit notes as a table in the order given, with the total at the end."""
    notes = list(notes)
    if not notes:
        return "No credit notes"
    rows = [
        [note.number, note.issue_date.isoformat(), note.invoice_number, note.reason_code.value, fmt(note.total)]
        for note in notes
    ]
    rows.append(["Total", "", "", "", fmt(sum((note.total for note in notes), Decimal("0.00")))])
    return "\n".join(text_table(["Credit note", "Issued", "Invoice", "Reason", "Total"], rows, right_aligned={4}))


def render_credit_note_with_invoice(credit_note: CreditNote, invoice: Invoice) -> str:
    """Return the credit note followed by where it leaves the invoice it credits.

    The lines show the total of the invoice, everything credited so far and
    what is left to credit.
    """
    summary = credit_summary(invoice)
    position = key_value_rows(
        [
            (f"Invoice {invoice.number}" if invoice.number else "Invoice", fmt(invoice.total)),
            ("Credited so far", fmt(summary.credited)),
            ("Left to credit", fmt(summary.remaining)),
        ]
    )
    return join_sections([[render_credit_note(credit_note)], position])


def credit_note_total(credit_note: CreditNote) -> Decimal:
    """Return the amount a credit note gives back: its net plus its tax."""
    totals = credit_note.totals
    return rnd(totals.net + totals.tax)


def render_html(invoice: Invoice) -> str:
    """Return the invoice as an HTML table."""
    rows = "".join(
        f"<tr><td>{escape(li.description)}</td><td>{li.quantity}</td><td>{fmt(li.unit_price)}</td></tr>" for li in invoice.line_items
    )
    return f"<table>{rows}<tr><td>Total</td><td>{fmt(invoice.total)}</td></tr></table>"
