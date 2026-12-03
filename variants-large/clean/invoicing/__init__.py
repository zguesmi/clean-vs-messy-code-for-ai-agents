"""Invoicing library."""

from invoicing.catalog.catalog import Catalog
from invoicing.catalog.price_list import PriceList
from invoicing.catalog.product import Product
from invoicing.core.errors import (
    CouponError,
    DuplicateProductError,
    InvoicingError,
    UnknownJurisdictionError,
    UnknownProductError,
)
from invoicing.customers.address import Address
from invoicing.customers.customer import Customer, CustomerTier
from invoicing.discounts.coupons import Coupon
from invoicing.documents.line_item import LineItem
from invoicing.documents.totals import InvoiceTotals
from invoicing.invoices.invoice import Invoice
from invoicing.rendering.invoice_text import render_invoice
from invoicing.tax.calculation import TaxLine
from invoicing.tax.category import TaxCategory
from invoicing.tax.jurisdictions import DEFAULT_TAX_TABLE
from invoicing.tax.rates import TaxRates
from invoicing.tax.table import TaxTable

__all__ = [
    "DEFAULT_TAX_TABLE", "Address", "Catalog", "Coupon", "CouponError", "Customer", "CustomerTier",
    "DuplicateProductError", "Invoice", "InvoiceTotals", "InvoicingError", "LineItem", "PriceList",
    "Product", "TaxCategory", "TaxLine", "TaxRates", "TaxTable", "UnknownJurisdictionError",
    "UnknownProductError", "render_invoice",
]
