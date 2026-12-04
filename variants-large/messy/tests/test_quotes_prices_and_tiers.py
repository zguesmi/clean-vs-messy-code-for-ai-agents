from datetime import date
from decimal import Decimal

import pytest

from conftest import make_customer
from invoicing import (
    CustomerRegistry,
    CustomerTier,
    DEFAULT_TAX_TABLE,
    InvoicingError,
    PriceList,
    Product,
    customer_aging,
    render_tax_table,
)
from ledger_helpers import ledger_with, make_invoice

PEN = Product("PN-01", "Pen", Decimal("1.20"))
PRICES = PriceList({"PN-01": Decimal("1.00")}, breaks={"PN-01": [(10, Decimal("0.80"))]}, valid_until=date(2026, 6, 30))


def test_price_quote_names_the_source_of_the_price():
    contract = PRICES.quote(PEN, 1, date(2026, 3, 1))
    broken = PRICES.quote(PEN, 10, date(2026, 3, 1))
    late = PRICES.quote(PEN, 10, date(2026, 7, 1))
    unknown = PRICES.quote(Product("XX-01", "X", Decimal("5.00")), 1)
    higher = PriceList({"PN-01": Decimal("9.00")}).quote(PEN)

    assert [(q.unit_price, q.reason) for q in (contract, broken, late, unknown, higher)] == [
        (Decimal("1.00"), "contract price"),
        (Decimal("0.80"), "quantity break"),
        (Decimal("1.20"), "list price (outside validity)"),
        (Decimal("5.00"), "list price"),
        (Decimal("1.20"), "list price (contract price is higher)"),
    ]


def test_price_quote_totals_and_savings():
    quote = PRICES.quote(PEN, 10)

    assert (quote.total, quote.saving, quote.sku, quote.quantity) == (Decimal("8.00"), Decimal("4.00"), "PN-01", 10)
    assert PRICES.quote(Product("XX-01", "X", Decimal("5.00")), 3).saving == Decimal("0.00")


def test_customer_aging_row_or_zeros():
    ledger = ledger_with(make_invoice("INV-1", "100.00"))

    row = customer_aging(ledger, "C-1", date(2026, 4, 11))

    assert (row.customer_name, row.days_1_30, row.total) == ("Acme Ltd", Decimal("100.00"), Decimal("100.00"))
    empty = customer_aging(ledger, "C-9", date(2026, 4, 11))
    assert (empty.customer_name, empty.total) == ("", Decimal("0.00"))


def test_tax_table_text_lists_rates_and_can_be_limited():
    text = render_tax_table(DEFAULT_TAX_TABLE, ["de", "fr", "xx"])

    assert [line.split()[:1] + line.split()[-2:] for line in text.splitlines()[2:]] == [["DE", "19%", "7%"], ["FR", "20%", "5.5%"]]
    assert "Germany" in text
    assert render_tax_table(DEFAULT_TAX_TABLE, ["xx"]) == "No jurisdictions"
    assert len(render_tax_table(DEFAULT_TAX_TABLE).splitlines()) == len(DEFAULT_TAX_TABLE.jurisdictions()) + 2


def test_set_tiers_moves_customers_and_reports_the_changes():
    registry = CustomerRegistry([make_customer("C-1", "A"), make_customer("C-2", "B", tier=CustomerTier.GOLD), make_customer("C-3", "C")])

    changed = registry.set_tiers({"C-1": CustomerTier.SILVER, "C-2": CustomerTier.GOLD, "C-3": CustomerTier.GOLD})

    assert changed == {"C-1": (CustomerTier.STANDARD, CustomerTier.SILVER), "C-3": (CustomerTier.STANDARD, CustomerTier.GOLD)}
    assert [c.tier for c in registry] == [CustomerTier.SILVER, CustomerTier.GOLD, CustomerTier.GOLD]


def test_set_tiers_changes_nothing_when_a_customer_is_unknown():
    registry = CustomerRegistry([make_customer("C-1", "A")])

    with pytest.raises(InvoicingError):
        registry.set_tiers({"C-1": CustomerTier.GOLD, "C-9": CustomerTier.GOLD})

    assert registry.get("C-1").tier is CustomerTier.STANDARD
