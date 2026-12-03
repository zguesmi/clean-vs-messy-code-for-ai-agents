"""Payment terms: when an invoice is due."""

from datetime import date, timedelta

from invoicing.customers.customer import Customer, CustomerTier

# Days the customer has to pay, counted from the issue date.
PAYMENT_TERMS_DAYS = {
    CustomerTier.STANDARD: 30,
    CustomerTier.SILVER: 45,
    CustomerTier.GOLD: 60,
}


def payment_terms_days(customer: Customer | None) -> int:
    """Return the days a customer has to pay. No customer gets standard terms."""
    tier = customer.tier if customer else CustomerTier.STANDARD
    return PAYMENT_TERMS_DAYS[tier]


def due_date(issue_date: date, customer: Customer | None) -> date:
    """Return the day the invoice must be paid by: the issue date plus the payment terms."""
    return issue_date + timedelta(days=payment_terms_days(customer))
