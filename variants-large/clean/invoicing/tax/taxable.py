"""Whether a customer is taxed, and with which rates."""

from invoicing.customers.customer import Customer
from invoicing.tax.rates import TaxRates
from invoicing.tax.table import TaxTable


def is_taxed(customer: Customer | None) -> bool:
    """Return True if documents for the customer carry tax.

    A document without a customer and a tax exempt customer carry no tax.
    """
    return customer is not None and not customer.tax_exempt


def tax_rates_for(customer: Customer | None, tax_table: TaxTable) -> TaxRates | None:
    """Rates to charge the customer, or None when the document carries no tax.

    Raise UnknownJurisdictionError for a taxable customer the table does not cover.
    """
    if not is_taxed(customer):
        return None
    return tax_table.rates_for(customer.address)
