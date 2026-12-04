"""Whether a customer is taxed, and with which rates."""

from collections.abc import Iterable
from datetime import date
from enum import Enum

from invoicing.customers.customer import Customer
from invoicing.tax.rates import TaxRates
from invoicing.tax.table import TaxTable


class TaxTreatment(Enum):
    """How the tax of a document is handled."""

    TAXED = "taxed"
    EXEMPT = "exempt"
    REVERSE_CHARGE = "reverse charge"
    NO_CUSTOMER = "no customer"


def is_taxed(customer: Customer | None) -> bool:
    """Return True if documents for the customer carry tax.

    A document without a customer and a tax exempt customer carry no tax.
    """
    return customer is not None and not customer.tax_exempt


def tax_treatment(customer: Customer | None, tax_table: TaxTable) -> TaxTreatment:
    """Return how documents for a customer are taxed under a tax table.

    A tax exempt customer is exempt, also when the customer has a VAT ID.
    """
    if customer is None:
        return TaxTreatment.NO_CUSTOMER
    if customer.tax_exempt:
        return TaxTreatment.EXEMPT
    if tax_table.is_reverse_charge(customer):
        return TaxTreatment.REVERSE_CHARGE
    return TaxTreatment.TAXED


def tax_rates_for(customer: Customer | None, tax_table: TaxTable, on: date | None = None) -> TaxRates | None:
    """Rates to charge the customer on a day, or None when the document carries no tax.

    Raise UnknownJurisdictionError for a taxable customer the table does not cover.
    """
    if tax_treatment(customer, tax_table) is not TaxTreatment.TAXED:
        return None
    return tax_table.rates_for(customer.address, on)


def explain_treatment(customer: Customer | None, tax_table: TaxTable, on: date | None = None) -> str:
    """Return in a sentence how documents for a customer are taxed and why.

    Support staff use it to answer "why is there no tax on my invoice".
    """
    treatment = tax_treatment(customer, tax_table)
    if treatment is TaxTreatment.NO_CUSTOMER:
        return "Documents without a customer carry no tax."
    if treatment is TaxTreatment.EXEMPT:
        return f"{customer.name} is tax exempt, so documents carry no tax."
    if treatment is TaxTreatment.REVERSE_CHARGE:
        return (
            f"{customer.name} has VAT ID {customer.vat_id} in another EU country than the seller "
            f"({tax_table.home_country}), so the buyer pays the tax: reverse charge."
        )
    rates = tax_table.rates_for(customer.address, on)
    return f"{customer.name} is taxed in {tax_table.jurisdiction_for(customer.address)}: {rates.describe()}."


def treatment_counts(customers: Iterable[Customer | None], tax_table: TaxTable) -> dict[TaxTreatment, int]:
    """Count how many customers fall under each tax treatment. Every treatment is in the result, with zero for none."""
    counts = {treatment: 0 for treatment in TaxTreatment}
    for customer in customers:
        counts[tax_treatment(customer, tax_table)] += 1
    return counts
