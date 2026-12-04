from datetime import date
from decimal import Decimal

import pytest

from conftest import make_customer
from invoicing import (
    Bundle,
    CreditNoteError,
    CreditReason,
    CustomerTier,
    DEFAULT_SHIPPING_RATES,
    Invoice,
    LineItem,
    Order,
    Product,
    compare_totals,
    credit_bundle_component,
    credit_invoice,
    credit_price_difference,
    credit_shipping,
    credit_summary,
    net_lines,
    uncredited_lines,
)

DAY = date(2026, 3, 2)
NOTEBOOK = Product("NB-01", "Notebook", Decimal("2.50"))
PEN = Product("PN-01", "Pen", Decimal("1.20"))


def _invoice(customer=None, *lines):
    invoice = Invoice(customer or make_customer(tax_exempt=True), issue_date=DAY, number="INV-1")
    for line in lines or [LineItem("Chair", Decimal("100.00"), 3, sku="CH-01")]:
        invoice.add(line)
    return invoice


def test_credit_note_keeps_its_reason_code():
    note = credit_invoice(_invoice(), reason_code=CreditReason.DAMAGED)

    assert note.reason_code is CreditReason.DAMAGED


def test_reason_code_defaults_to_other():
    assert credit_invoice(_invoice()).reason_code is CreditReason.OTHER


def test_credit_note_counts_credited_units_and_describes_itself():
    note = credit_invoice(_invoice(), [LineItem("Chair", Decimal("100.00"), 2, sku="CH-01")], reason_code=CreditReason.RETURN)

    assert note.credited_quantity("CH-01") == 2
    assert note.describe() == "Credit note CN-INV-1-01, return, 200.00"


def test_price_difference_credits_old_price_less_new_price_for_every_unit():
    invoice = _invoice()

    note = credit_price_difference(invoice, "ch-01", Decimal("90.00"))

    assert note.total == Decimal("30.00")
    assert note.reason_code is CreditReason.PRICE_ADJUSTMENT
    assert note.line_items[0].description == "Chair (price adjustment)"


def test_price_adjustment_leaves_the_units_creditable_within_the_invoice_total():
    invoice = _invoice()
    credit_price_difference(invoice, "CH-01", Decimal("90.00"))

    note = credit_invoice(invoice, [LineItem("Chair", Decimal("100.00"), 2, sku="CH-01")])

    assert note.total == Decimal("200.00")
    assert credit_summary(invoice).credited == Decimal("230.00")
    with pytest.raises(CreditNoteError, match="more than its total"):
        credit_invoice(invoice)


def test_price_adjustment_cannot_push_the_credits_above_the_invoice_total():
    invoice = _invoice()
    credit_invoice(invoice, [LineItem("Chair", Decimal("100.00"), 3, sku="CH-01")])

    with pytest.raises(CreditNoteError):
        credit_price_difference(invoice, "CH-01", Decimal("50.00"))


def test_price_difference_needs_a_lower_price_and_a_line_with_the_sku():
    invoice = _invoice()

    with pytest.raises(CreditNoteError, match="not below"):
        credit_price_difference(invoice, "CH-01", Decimal("100.00"))
    with pytest.raises(CreditNoteError, match="no uncredited units"):
        credit_price_difference(invoice, "XX-01", Decimal("1.00"))


def test_bundle_component_credit_is_its_share_of_the_bundle_price():
    bundle = Bundle("SET-1", "Desk set", [(NOTEBOOK, 2), (PEN, 1)], Decimal("5.00"))
    invoice = _invoice(None, LineItem("Desk set", Decimal("5.00"), 2, sku="SET-1"))

    note = credit_bundle_component(invoice, bundle, "pn-01", 2)

    assert note.total == Decimal("1.94")
    assert note.line_items[0].description == "Pen of Desk set"


def test_bundle_component_credit_errors():
    bundle = Bundle("SET-1", "Desk set", [(NOTEBOOK, 2), (PEN, 1)], Decimal("5.00"))
    invoice = _invoice(None, LineItem("Desk set", Decimal("5.00"), 1, sku="SET-1"))

    with pytest.raises(CreditNoteError, match="not a component"):
        credit_bundle_component(invoice, bundle, "XX-01")
    with pytest.raises(CreditNoteError, match="fewer than 2"):
        credit_bundle_component(invoice, bundle, "PN-01", 2)
    with pytest.raises(CreditNoteError, match="at least 1"):
        credit_bundle_component(invoice, bundle, "PN-01", 0)


def test_shipping_credit_takes_the_shipping_line():
    order = Order(make_customer(tax_exempt=True), order_date=DAY, shipping_rates=DEFAULT_SHIPPING_RATES)
    order.add(LineItem("Chair", Decimal("10.00"), 1, sku="CH-01", weight_grams=100))
    order.confirm()
    order.ship("CH-01", 1, DAY)
    invoice = order.invoice_shipped(DAY)

    note = credit_shipping(invoice, reason="Late delivery")

    assert note.total == Decimal("4.90")
    assert note.reason == "Late delivery"
    with pytest.raises(CreditNoteError):
        credit_shipping(invoice)


def test_invoice_without_shipping_cannot_credit_shipping():
    with pytest.raises(CreditNoteError, match="no shipping"):
        credit_shipping(_invoice())


def test_credit_summary_tracks_credited_and_remaining():
    invoice = _invoice()

    assert credit_summary(invoice).remaining == Decimal("300.00")
    credit_invoice(invoice, [LineItem("Chair", Decimal("100.00"), 1, sku="CH-01")])
    summary = credit_summary(invoice)

    assert (summary.credited, summary.remaining, summary.notes) == (Decimal("100.00"), Decimal("200.00"), 1)
    assert not summary.fully_credited


def test_credit_summary_of_a_fully_credited_invoice():
    invoice = _invoice()
    credit_invoice(invoice)

    assert credit_summary(invoice).fully_credited


def test_uncredited_lines_show_what_can_still_be_credited():
    invoice = _invoice(None, LineItem("Chair", Decimal("100.00"), 3, sku="CH-01"), LineItem("Desk", Decimal("50.00"), 1, sku="DK-01"))
    credit_invoice(invoice, [LineItem("Chair", Decimal("100.00"), 2, sku="CH-01"), LineItem("Desk", Decimal("50.00"), 1, sku="DK-01")])

    assert uncredited_lines(invoice) == (LineItem("Chair", Decimal("100.00"), 1, sku="CH-01"),)


# Document totals helpers


def test_net_lines_share_the_discount_in_whole_cents():
    gold = make_customer(tier=CustomerTier.GOLD, tax_exempt=True)
    invoice = _invoice(gold, LineItem("A", Decimal("10.00"), 1), LineItem("B", Decimal("10.00"), 1), LineItem("C", Decimal("10.01"), 1))

    nets = net_lines(invoice.line_items, invoice.totals)

    assert sum(item.discount for item in nets) == invoice.totals.discount_total
    assert sum(item.net for item in nets) == invoice.totals.net
    assert [item.line.description for item in nets] == ["A", "B", "C"]


def test_net_lines_without_a_discount_keep_the_line_totals():
    invoice = _invoice()

    (only,) = net_lines(invoice.line_items, invoice.totals)

    assert (only.discount, only.net) == (Decimal("0.00"), Decimal("300.00"))


def test_net_lines_of_no_lines_are_empty():
    assert net_lines((), Invoice().totals) == ()


def test_compare_totals_gives_the_differences():
    first = _invoice().totals
    second = _invoice(None, LineItem("Chair", Decimal("100.00"), 5, sku="CH-01")).totals

    difference = compare_totals(first, second)

    assert (difference.subtotal, difference.total, difference.tax) == (Decimal("200.00"), Decimal("200.00"), Decimal("0.00"))
