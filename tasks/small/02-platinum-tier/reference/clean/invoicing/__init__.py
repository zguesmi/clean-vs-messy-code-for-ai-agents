"""Invoicing library: customers, products, discounts, tax, and invoice totals.

Import everything from the package root. The names in __all__ are the public
API. Module paths inside the package are internal and may change.

Customers
    Address(country, region="")
    Customer(customer_id, name, address, tier=CustomerTier.STANDARD, tax_exempt=False)
    CustomerTier: STANDARD, SILVER, GOLD, PLATINUM

Products and pricing
    Product(sku, name, unit_price, tax_category=TaxCategory.STANDARD)
    Catalog(products=()): add, get, products, len(), "sku" in catalog
    PriceList(prices_by_sku=None): price_for(product)

Line items
    LineItem(description, unit_price, quantity, tax_category=TaxCategory.STANDARD, sku="")
    LineItem.from_product(product, quantity, unit_price=None), LineItem.total

Discounts
    Coupon(code, percent_off=None, amount_off=None, minimum_subtotal=0, expires_on=None)
    Coupon.discount_for(amount), Coupon.is_expired_on(day)
    Tier discounts: SILVER 5%, GOLD 10%, PLATINUM 15% off the subtotal.

Tax
    TaxCategory: STANDARD, REDUCED, ZERO
    TaxRates(standard, reduced): rate_for(category)
    TaxTable(rates_by_jurisdiction): rates_for(address), covers(address)
    DEFAULT_TAX_TABLE

Invoices
    Invoice(customer=None, *, issue_date=None, number="", tax_table=DEFAULT_TAX_TABLE)
    Invoice.add, add_product, remove, line_items
    Invoice.apply_coupon, remove_coupon, coupon
    Invoice.totals, subtotal, discount_total, tax, total
    Invoice.payment_terms_days, due_date, is_overdue_on, late_fee_on, amount_due_on
    InvoiceTotals: subtotal, tier_discount, coupon_discount, tax_lines,
        discount_total, net, tax, total
    TaxLine: category, rate, taxable_amount, tax
    render_invoice(invoice)

Errors
    InvoicingError, a ValueError, is the base of UnknownProductError,
    DuplicateProductError, UnknownJurisdictionError, and CouponError.

Money amounts are Decimal. Floats are rejected with TypeError.
"""

from invoicing.catalog import Catalog, Product
from invoicing.customer import Address, Customer, CustomerTier
from invoicing.discounts import Coupon
from invoicing.errors import (
    CouponError,
    DuplicateProductError,
    InvoicingError,
    UnknownJurisdictionError,
    UnknownProductError,
)
from invoicing.invoice import Invoice
from invoicing.line_item import LineItem
from invoicing.pricing import PriceList
from invoicing.render import render_invoice
from invoicing.tax import DEFAULT_TAX_TABLE, TaxCategory, TaxRates, TaxTable
from invoicing.totals import InvoiceTotals, TaxLine

__all__ = [
    "DEFAULT_TAX_TABLE",
    "Address",
    "Catalog",
    "Coupon",
    "CouponError",
    "Customer",
    "CustomerTier",
    "DuplicateProductError",
    "Invoice",
    "InvoiceTotals",
    "InvoicingError",
    "LineItem",
    "PriceList",
    "Product",
    "TaxCategory",
    "TaxLine",
    "TaxRates",
    "TaxTable",
    "UnknownJurisdictionError",
    "UnknownProductError",
    "render_invoice",
]
