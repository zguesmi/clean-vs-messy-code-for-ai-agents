from datetime import date, timedelta
from decimal import Decimal

import pytest

from invoicing import (
    Address,
    Coupon,
    CouponError,
    Customer,
    CustomerTier,
    Invoice,
    InvoicingError,
    LineItem,
    Product,
)


def _notebook(quantity: int = 1) -> LineItem:
    return LineItem("Notebook", unit_price=Decimal("2.50"), quantity=quantity)


def _pen(quantity: int = 1) -> LineItem:
    return LineItem("Pen", unit_price=Decimal("1.20"), quantity=quantity)


def test_empty_invoice_totals_zero():
    assert Invoice().total == Decimal("0.00")


def test_invoice_total_sums_line_items():
    invoice = Invoice()
    invoice.add(_notebook(4))
    invoice.add(_pen(3))

    assert invoice.total == Decimal("13.60")


def test_invoice_total_is_rounded_to_cents():
    invoice = Invoice()
    invoice.add(LineItem("Screw", unit_price=Decimal("0.125"), quantity=3))

    assert invoice.total == Decimal("0.38")


def test_invoice_lists_line_items_in_order_added():
    invoice = Invoice()
    invoice.add(_notebook())
    invoice.add(_pen())

    assert invoice.line_items == (_notebook(), _pen())


def test_invoice_adds_catalog_product_at_list_price():
    invoice = Invoice()

    line = invoice.add_product(Product("NB-01", "Notebook", unit_price=Decimal("2.50")), quantity=2)

    assert invoice.line_items == (line,)
    assert line.sku == "NB-01"
    assert invoice.total == Decimal("5.00")


def test_removing_a_line_drops_it_from_the_total():
    invoice = Invoice()
    invoice.add(_notebook())
    invoice.add(_pen())

    invoice.remove(_notebook())

    assert invoice.line_items == (_pen(),)
    assert invoice.total == Decimal("1.20")


def test_removing_a_missing_line_raises():
    with pytest.raises(InvoicingError):
        Invoice().remove(_pen())


def test_issue_date_defaults_to_today():
    assert Invoice().issue_date == date.today()


def test_invoice_number_is_optional_and_trimmed():
    assert Invoice().number == ""
    assert Invoice(number=" INV-7 ").number == "INV-7"


def test_invoice_keeps_its_customer():
    customer = Customer("C-1", "Acme Ltd", Address("DE"))

    assert Invoice(customer).customer == customer


def test_applied_coupon_can_be_read_back_and_removed():
    invoice = Invoice()
    invoice.add(_notebook(4))
    coupon = Coupon("FIVEOFF", amount_off=Decimal("5"))

    invoice.apply_coupon(coupon)
    assert invoice.coupon == coupon
    assert invoice.total == Decimal("5.00")

    invoice.remove_coupon()
    assert invoice.coupon is None
    assert invoice.total == Decimal("10.00")


def test_invoice_takes_only_one_coupon():
    invoice = Invoice()
    invoice.apply_coupon(Coupon("FIVEOFF", amount_off=Decimal("5")))

    with pytest.raises(CouponError):
        invoice.apply_coupon(Coupon("SAVE10", percent_off=Decimal("10")))


def test_coupon_expired_on_the_issue_date_is_refused():
    invoice = Invoice(issue_date=date(2026, 1, 1))

    with pytest.raises(CouponError):
        invoice.apply_coupon(Coupon("XMAS", percent_off=Decimal("10"), expires_on=date(2025, 12, 31)))


def test_coupon_expiring_on_the_issue_date_is_accepted():
    invoice = Invoice(issue_date=date(2025, 12, 31))

    invoice.apply_coupon(Coupon("XMAS", percent_off=Decimal("10"), expires_on=date(2025, 12, 31)))

    assert invoice.coupon is not None


@pytest.mark.parametrize(
    "tier, days",
    [(CustomerTier.STANDARD, 30), (CustomerTier.SILVER, 45), (CustomerTier.GOLD, 60)],
)
def test_due_date_follows_the_customer_tier_payment_terms(tier, days):
    issued = date(2026, 3, 2)
    customer = Customer("C-1", "Acme Ltd", Address("DE"), tier=tier)

    invoice = Invoice(customer, issue_date=issued)

    assert invoice.payment_terms_days == days
    assert invoice.due_date == issued + timedelta(days=days)


def test_invoice_without_customer_is_due_in_30_days():
    assert Invoice(issue_date=date(2026, 3, 2)).due_date == date(2026, 4, 1)


def test_invoice_is_overdue_only_after_its_due_date():
    invoice = Invoice(issue_date=date(2026, 3, 2))

    assert not invoice.is_overdue_on(date(2026, 4, 1))
    assert invoice.is_overdue_on(date(2026, 4, 2))


def _overdue_invoice() -> Invoice:
    # 200.00, no customer, due 2026-04-01
    invoice = Invoice(issue_date=date(2026, 3, 2))
    invoice.add(LineItem("Chair", unit_price=Decimal("100.00"), quantity=2))
    return invoice


@pytest.mark.parametrize(
    "paid_on, late_fee",
    [
        (date(2026, 4, 1), "0.00"),
        (date(2026, 4, 2), "3.00"),
        (date(2026, 5, 1), "3.00"),
        (date(2026, 5, 2), "6.00"),
    ],
)
def test_late_fee_is_charged_per_started_30_days_overdue(paid_on, late_fee):
    invoice = _overdue_invoice()

    assert invoice.late_fee_on(paid_on) == Decimal(late_fee)
    assert invoice.amount_due_on(paid_on) == Decimal("200.00") + Decimal(late_fee)


def test_late_fee_is_a_share_of_the_total_after_tax():
    # 100.00 + 19% = 119.00, 1.5% = 1.785 -> 1.79
    invoice = Invoice(Customer("C-1", "Acme Ltd", Address("DE")), issue_date=date(2026, 3, 2))
    invoice.add(LineItem("Chair", unit_price=Decimal("100.00"), quantity=1))

    assert invoice.late_fee_on(date(2026, 4, 2)) == Decimal("1.79")


def test_invoice_customer_cannot_be_swapped_after_creation():
    invoice = Invoice()

    with pytest.raises(AttributeError):
        invoice.customer = Customer("C-1", "Acme Ltd", Address("JP"))
