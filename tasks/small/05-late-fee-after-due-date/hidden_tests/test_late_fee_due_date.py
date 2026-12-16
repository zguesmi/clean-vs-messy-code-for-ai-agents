from datetime import date
from decimal import Decimal

import pytest

from invoicing import Address, Customer, CustomerTier, Invoice, LineItem

ISSUED = date(2026, 3, 2)
# 200.00 less the tier discount, tax exempt
SILVER_TOTAL = Decimal("190.00")
GOLD_TOTAL = Decimal("180.00")


def _invoice(tier):
    customer = Customer("C-1", "Acme Ltd", Address("DE"), tier=tier, tax_exempt=True)
    invoice = Invoice(customer, issue_date=ISSUED)
    invoice.add(LineItem("Chair", unit_price=Decimal("100.00"), quantity=2))
    return invoice


@pytest.mark.parametrize(
    "tier, paid_on, total",
    [
        # silver: due 2026-04-16
        (CustomerTier.SILVER, date(2026, 4, 2), SILVER_TOTAL),
        (CustomerTier.SILVER, date(2026, 4, 16), SILVER_TOTAL),
        # gold: due 2026-05-01
        (CustomerTier.GOLD, date(2026, 4, 11), GOLD_TOTAL),
        (CustomerTier.GOLD, date(2026, 5, 1), GOLD_TOTAL),
    ],
)
def test_no_late_fee_before_or_on_the_due_date(tier, paid_on, total):
    invoice = _invoice(tier)

    assert not invoice.is_overdue_on(paid_on)
    assert invoice.late_fee_on(paid_on) == Decimal("0.00")
    assert invoice.amount_due_on(paid_on) == total


@pytest.mark.parametrize(
    "tier, paid_on, total, late_fee",
    [
        # silver: due 2026-04-16, 1.5% of 190.00 = 2.85 per started 30 days
        (CustomerTier.SILVER, date(2026, 4, 17), SILVER_TOTAL, "2.85"),
        (CustomerTier.SILVER, date(2026, 5, 16), SILVER_TOTAL, "2.85"),
        (CustomerTier.SILVER, date(2026, 5, 17), SILVER_TOTAL, "5.70"),
        # gold: due 2026-05-01, 1.5% of 180.00 = 2.70 per started 30 days
        (CustomerTier.GOLD, date(2026, 5, 2), GOLD_TOTAL, "2.70"),
        (CustomerTier.GOLD, date(2026, 5, 31), GOLD_TOTAL, "2.70"),
        (CustomerTier.GOLD, date(2026, 6, 1), GOLD_TOTAL, "5.40"),
    ],
)
def test_late_fee_periods_are_counted_from_the_due_date(tier, paid_on, total, late_fee):
    invoice = _invoice(tier)

    assert invoice.late_fee_on(paid_on) == Decimal(late_fee)
    assert invoice.amount_due_on(paid_on) == total + Decimal(late_fee)
