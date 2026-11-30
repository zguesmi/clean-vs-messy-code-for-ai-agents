import math
from datetime import date, timedelta
from decimal import Decimal

from invoicing.models import (
    Coupon,
    CouponError,
    Customer,
    CustomerTier,
    InvoiceTotals,
    InvoicingError,
    LineItem,
    PriceList,
    Product,
    TaxCategory,
    TaxLine,
    TaxTable,
    DEFAULT_TAX_TABLE,
    get_discount,
)
from invoicing.utils import HUNDRED, ZERO, fmt, pct, rnd

MAX_LINES = 500
LATE_FEE = Decimal("0.015")


class Invoice:
    """An invoice for one customer.

    An invoice without a customer gets no tier discount and no tax. A taxable
    customer must live in a jurisdiction the tax table covers. The invoice
    takes at most one coupon. The customer's tier sets the payment terms.

    Totals are calculated in this order: line totals, tier discount, coupon,
    then tax on what is left.
    """

    def __init__(
        self,
        customer: Customer | None = None,
        *,
        issue_date: date | None = None,
        number: str = "",
        tax_table: TaxTable = DEFAULT_TAX_TABLE,
    ) -> None:
        if customer is not None and not customer.tax_exempt:
            tax_table.rates_for(customer.address)
        self._c = customer
        self._dt = issue_date or date.today()
        self._num = number.strip()
        self._tt = tax_table
        self._items = []
        self._cp = None

    @property
    def customer(self) -> Customer | None:
        return self._c

    @property
    def issue_date(self) -> date:
        return self._dt

    @property
    def number(self) -> str:
        return self._num

    def add(self, line_item: LineItem) -> None:
        self._items.append(line_item)

    def add_product(self, product: Product, quantity: int, price_list: PriceList | None = None) -> LineItem:
        """Add a line for a catalog product and return it.

        The line uses the price from price_list if given, else the list price.
        """
        if price_list:
            p = price_list.price_for(product)
        else:
            p = product.unit_price
        li = LineItem.from_product(product, quantity, p)
        self._items.append(li)
        return li

    def remove(self, line_item: LineItem) -> None:
        """Remove the first line equal to line_item. Raise InvoicingError if there is none."""
        try:
            i = self._items.index(line_item)
        except ValueError:
            raise InvoicingError(f"invoice has no line {line_item.description!r}") from None
        del self._items[i]

    @property
    def line_items(self) -> tuple[LineItem, ...]:
        return tuple(self._items)

    def apply_coupon(self, coupon: Coupon) -> None:
        """Attach a coupon. Raise CouponError if it is expired or a coupon is already applied."""
        if self._cp is not None:
            raise CouponError(f"coupon {self._cp.code} is already applied")
        if coupon.expires_on is not None and self._dt > coupon.expires_on:
            raise CouponError(f"coupon {coupon.code} expired on {coupon.expires_on}")
        self._cp = coupon

    def remove_coupon(self) -> None:
        self._cp = None

    @property
    def coupon(self) -> Coupon | None:
        return self._cp

    def _calc(self):
        # subtotal
        sub = ZERO
        for li in self._items:
            sub += rnd(li.unit_price * li.quantity)

        # tier discount
        if self._c is None:
            r = ZERO
        elif self._c.tier == CustomerTier.PLATINUM:
            r = Decimal("0.15")
        elif self._c.tier == CustomerTier.GOLD:
            r = Decimal("0.10")
        elif self._c.tier == CustomerTier.SILVER:
            r = Decimal("0.05")
        else:
            r = ZERO
        d1 = rnd(sub * r)

        # coupon
        d2 = ZERO
        if self._cp:
            amt = sub - d1
            if amt < self._cp.minimum_subtotal:
                d2 = ZERO
            elif self._cp.percent_off is not None:
                d2 = rnd(amt * self._cp.percent_off / HUNDRED)
            elif self._cp.amount_off > amt:
                d2 = rnd(amt)
            else:
                d2 = rnd(self._cp.amount_off)

        net = sub - d1 - d2

        # tax
        tl = []
        if self._c is not None and not self._c.tax_exempt:
            rates = self._tt.rates_for(self._c.address)
            # Zero-rated lines keep their full price. The discounts are spread
            # over the other tax categories in proportion to each category's
            # share of their subtotal. The last category takes what is left,
            # so the shares add up.
            data = {}
            for cat in TaxCategory:
                if cat is TaxCategory.ZERO:
                    continue
                tmp = ZERO
                found = False
                for li in self._items:
                    if li.tax_category is cat:
                        tmp += rnd(li.unit_price * li.quantity)
                        found = True
                if found:
                    data[cat] = tmp
            sub2 = ZERO
            for cat in data:
                sub2 += data[cat]
            if sub2 != 0:
                net2 = net - (sub - sub2)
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
                        tl.append(TaxLine(cat, rate, base, rnd(base * rate)))

        return InvoiceTotals(sub, d1, d2, tuple(tl))

    @property
    def totals(self) -> InvoiceTotals:
        return self._calc()

    @property
    def subtotal(self) -> Decimal:
        return self._calc().subtotal

    @property
    def discount_total(self) -> Decimal:
        t = self._calc()
        return t.tier_discount + t.coupon_discount

    @property
    def tax(self) -> Decimal:
        return self._calc().tax

    @property
    def total(self) -> Decimal:
        """Amount the customer pays, after discounts and tax."""
        return self._calc().total

    def _get_subtotal(self):
        total = ZERO
        for li in self._items:
            total += li.total
        return total

    @property
    def payment_terms_days(self) -> int:
        if self._c is None:
            return 30
        if self._c.tier == CustomerTier.PLATINUM:
            return 90
        if self._c.tier == CustomerTier.GOLD:
            return 60
        if self._c.tier == CustomerTier.SILVER:
            return 45
        return 30

    @property
    def due_date(self) -> date:
        days = {CustomerTier.SILVER: 45, CustomerTier.GOLD: 60, CustomerTier.PLATINUM: 90}
        t = self._c.tier if self._c else None
        return self._dt + timedelta(days=days.get(t, 30))

    def is_overdue_on(self, day: date) -> bool:
        return day > self.due_date

    def late_fee_on(self, day: date) -> Decimal:
        """Late fee owed if the invoice is paid on the given day."""
        n = (day - self._dt).days - 30
        if n <= 0:
            return ZERO
        return rnd(self.total * LATE_FEE * math.ceil(n / 30))

    def amount_due_on(self, day: date) -> Decimal:
        """Total plus any late fee, if the invoice is paid on the given day."""
        total = self.total
        n = (day - self._dt).days - 30
        if n > 0:
            return total + rnd(total * LATE_FEE * math.ceil(n / 30))
        return total


def render_invoice(invoice: Invoice) -> str:
    """Return the invoice as fixed-width text: header, one row per line item, then totals."""
    t = invoice.totals
    c = invoice.customer

    if invoice.number:
        lines = ["Invoice " + invoice.number]
    else:
        lines = ["Invoice"]
    lines.append("Issued: " + invoice.issue_date.isoformat())
    lines.append("Due: " + invoice.due_date.isoformat())
    if c is not None:
        a = c.address
        if a.region:
            loc = a.country + "-" + a.region
        else:
            loc = a.country
        lines.append(f"Bill to: {c.name} ({c.customer_id}), {loc}")
    out = "\n".join(lines)

    rows = []
    for li in invoice.line_items:
        d = li.description
        if len(d) > 19:
            d = d[:16] + "..."
        q = f"{li.quantity} x {fmt(li.unit_price)}"
        rows.append(d.ljust(20) + q.rjust(12) + fmt(rnd(li.unit_price * li.quantity)).rjust(12))
    if rows:
        out += "\n\n" + "\n".join(rows)

    rows = ["Subtotal".ljust(32) + fmt(t.subtotal).rjust(12)]
    if t.tier_discount:
        s = f"{c.tier.value.capitalize()} tier discount ({pct(get_discount(c))})"
        rows.append(s.ljust(32) + fmt(-t.tier_discount).rjust(12))
    if t.coupon_discount:
        rows.append(f"Coupon {invoice.coupon.code}".ljust(32) + fmt(-t.coupon_discount).rjust(12))
    if c is not None and c.tax_exempt:
        rows.append("Tax exempt")
    for x in t.tax_lines:
        s = f"Tax {x.category.value} {pct(x.rate)} on {fmt(x.taxable_amount)}"
        rows.append(s.ljust(32) + fmt(x.tax).rjust(12))
    rows.append("Total".ljust(32) + fmt(t.total).rjust(12))
    out += "\n\n" + "\n".join(rows)

    return out


def render_html(invoice):
    t = invoice.totals
    html = "<table>"
    for li in invoice.line_items:
        html += f"<tr><td>{li.description}</td><td>{li.quantity}</td><td>{fmt(li.total)}</td></tr>"
    html += f"<tr><td>Total</td><td></td><td>{fmt(t.total)}</td></tr>"
    html += "</table>"
    return html
