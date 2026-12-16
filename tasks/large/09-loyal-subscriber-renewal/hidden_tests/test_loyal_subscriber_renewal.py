from datetime import date
from decimal import Decimal

from invoicing import Address, Customer, CustomerTier, Plan, Subscription

# A monthly plan of 100.00, renewed on the first of four months. The first two
# renewals pay the full price. The third and the fourth take 5% off.
RENEWAL_DAYS = [date(2026, 1, 1), date(2026, 2, 1), date(2026, 3, 1), date(2026, 4, 1)]
EXPECTED_PRICES = [Decimal("100.00"), Decimal("100.00"), Decimal("95.00"), Decimal("95.00")]


def _subscription():
    customer = Customer("C-1", "Acme Ltd", Address("DE"), CustomerTier.STANDARD)
    return Subscription(customer, Plan("BASIC", "Basic", Decimal("100.00")), RENEWAL_DAYS[0])


def test_renew_takes_5_percent_off_from_the_third_renewal():
    subscription = _subscription()

    invoices = [subscription.renew(day) for day in RENEWAL_DAYS]

    assert [invoice.totals.subtotal for invoice in invoices] == EXPECTED_PRICES


def test_renewal_preview_takes_5_percent_off_from_the_third_renewal():
    subscription = _subscription()

    previews = []
    for day in RENEWAL_DAYS:
        previews.append(subscription.preview_renewal(day).subtotal)
        subscription.renew(day)

    assert previews == EXPECTED_PRICES
