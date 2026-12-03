"""Shared builders for the visible tests. They use the public API only."""

from datetime import date
from decimal import Decimal

import pytest

from invoicing import (
    Address,
    Catalog,
    Customer,
    CustomerTier,
    Product,
    TaxCategory,
)

DAY = date(2026, 3, 2)


def money(text: str) -> Decimal:
    return Decimal(text)


def make_customer(
    customer_id: str = "C-1",
    name: str = "Acme Ltd",
    country: str = "DE",
    region: str = "",
    tier: CustomerTier = CustomerTier.STANDARD,
    tax_exempt: bool = False,
    credit_limit: Decimal | None = None,
) -> Customer:
    return Customer(customer_id, name, Address(country, region), tier, tax_exempt, credit_limit)


@pytest.fixture
def customer() -> Customer:
    return make_customer()


@pytest.fixture
def exempt_customer() -> Customer:
    return make_customer(tax_exempt=True)


@pytest.fixture
def notebook() -> Product:
    return Product("NB-01", "Notebook", Decimal("2.50"))


@pytest.fixture
def pen() -> Product:
    return Product("PN-01", "Pen", Decimal("1.20"))


@pytest.fixture
def book() -> Product:
    return Product("BK-01", "Book", Decimal("20.00"), TaxCategory.REDUCED)


@pytest.fixture
def catalog(notebook, pen, book) -> Catalog:
    return Catalog([notebook, pen, book])
