from datetime import date
from decimal import Decimal

import pytest

from conftest import make_customer
from invoicing import (
    Coupon,
    CreditNote,
    CustomerTier,
    DEFAULT_SHIPPING_RATES,
    DEFAULT_TAX_TABLE,
    Invoice,
    LineItem,
    Order,
    OrderError,
    ShippingRates,
    TaxCategory,
    TaxTreatment,
    calculation_steps,
    quantities_by_sku,
    shipping_quote,
    tax_by_category,
    tier_progress,
    totals_to_dict,
    treatment_counts,
)

DAY = date(2026, 3, 2)


def _invoice():
    invoice = Invoice(make_customer(tier=CustomerTier.SILVER), issue_date=DAY)
    invoice.add(LineItem("Chair", Decimal("100.00"), 2))
    invoice.add(LineItem("Book", Decimal("20.00"), 1, TaxCategory.REDUCED))
    invoice.apply_coupon(Coupon("TEN", percent_off=Decimal("10")))
    return invoice


def test_calculation_steps_follow_the_order_of_the_calculation():
    invoice = _invoice()

    steps = calculation_steps(invoice.totals, invoice.customer, invoice.coupon)

    assert steps == (
        "Subtotal of the lines: 220.00",
        "Less silver tier discount: 11.00",
        "Less coupon TEN: 20.90",
        "Net after discounts: 188.10",
        "Plus standard tax 19% on 171.00: 32.49",
        "Plus reduced tax 7% on 17.10: 1.20",
        "Total: 221.79",
    )


def test_calculation_steps_leave_out_what_changed_nothing():
    invoice = Invoice(make_customer(tax_exempt=True), issue_date=DAY)
    invoice.add(LineItem("Chair", Decimal("10.00"), 1))

    assert calculation_steps(invoice.totals) == ("Subtotal of the lines: 10.00", "Net after discounts: 10.00", "Total: 10.00")


def test_totals_to_dict_has_text_amounts():
    data = totals_to_dict(_invoice().totals)

    assert (data["subtotal"], data["net"], data["tax"], data["total"]) == ("220.00", "188.10", "33.69", "221.79")
    assert data["tax_lines"][1] == {"category": "reduced", "rate": "0.07", "taxable_amount": "17.10", "tax": "1.20"}


def test_tax_by_category():
    assert tax_by_category(_invoice().totals) == {TaxCategory.STANDARD: Decimal("32.49"), TaxCategory.REDUCED: Decimal("1.20")}


def test_quantities_by_sku_adds_over_lines():
    lines = [LineItem("A", Decimal("1"), 2, sku="A-1"), LineItem("B", Decimal("1"), 1), LineItem("A", Decimal("2"), 3, sku="A-1")]

    assert quantities_by_sku(lines) == {"A-1": 5, "": 1}


@pytest.mark.parametrize("spend, earned, missing, progress", [("0.00", "standard", "5000.00", "0.0000"), ("2500.00", "standard", "2500.00", "0.5000"), ("5000.00", "silver", "15000.00", "0.2500"), ("25000.00", "gold", None, "1.0000")])
def test_tier_progress(spend, earned, missing, progress):
    result = tier_progress(Decimal(spend))

    assert result.earned_tier.value == earned
    assert result.missing == (None if missing is None else Decimal(missing))
    assert result.progress == Decimal(progress)
    assert (result.next_tier is None) == (missing is None)


def test_treatment_counts_cover_every_treatment():
    from invoicing import Address, Customer

    customers = [make_customer("C-1"), make_customer("C-2", tax_exempt=True), None, Customer("C-3", "Paris SA", Address("FR"), vat_id="FR12345678901"), make_customer("C-4")]

    assert treatment_counts(customers, DEFAULT_TAX_TABLE) == {
        TaxTreatment.TAXED: 2,
        TaxTreatment.EXEMPT: 1,
        TaxTreatment.REVERSE_CHARGE: 1,
        TaxTreatment.NO_CUSTOMER: 1,
    }


def test_shipment_problem_says_why_ship_would_refuse():
    order = Order(make_customer(tax_exempt=True), order_date=DAY)
    order.add(LineItem("Chair", Decimal("10.00"), 3, sku="CH-01"))
    assert "draft" in order.shipment_problem("CH-01", 1)
    order.confirm()

    assert order.shipment_problem("ch-01", 3) is None
    assert "only 3 on backorder" in order.shipment_problem("CH-01", 4)
    assert "no SKU XX-01" in order.shipment_problem("XX-01", 1)
    assert order.shipment_problem("CH-01", 0) == "quantity must be positive"
    with pytest.raises(OrderError):
        order.ship("CH-01", 4, DAY)
    assert order.quantities() == {"CH-01": 3}


def test_shipping_quote_charges_every_parcel():
    rates = ShippingRates([(1000, Decimal("5.00")), (2000, Decimal("8.00"))])

    charge, parcels = shipping_quote({"A": 5}, {"A": 800}, Decimal("10.00"), "DE", rates)

    assert len(parcels) == 3
    assert [parcel.weight_grams for parcel in parcels] == [1600, 1600, 800]
    assert charge == Decimal("21.00")


def test_shipping_quote_of_an_order_looks_at_the_goods_on_backorder():
    order = Order(make_customer(tax_exempt=True), order_date=DAY)
    order.add(LineItem("Chair", Decimal("10.00"), 5, sku="CH-01", weight_grams=300))
    order.confirm()

    charge, parcels = order.shipping_quote()
    assert (charge, len(parcels)) == (Decimal("7.90"), 1)

    order.ship("CH-01", 4, DAY)
    assert order.shipping_quote()[0] == Decimal("4.90")


def test_big_backorders_ship_free_in_the_quote():
    order = Order(make_customer(tax_exempt=True), order_date=DAY)
    order.add(LineItem("Desk", Decimal("150.00"), 1, sku="DK-01", weight_grams=20000))
    order.confirm()

    assert order.shipping_quote(DEFAULT_SHIPPING_RATES)[0] == Decimal("0.00")


def test_no_goods_cost_nothing_to_ship():
    order = Order(make_customer(tax_exempt=True), order_date=DAY)

    assert order.shipping_quote() == (Decimal("0.00"), ())


def test_credit_note_tax_and_net():
    note = CreditNote(make_customer(), "CN-1", [LineItem("Chair", Decimal("100.00"), 1)], issue_date=DAY)

    assert (note.net_credited, note.tax_credited, note.total) == (Decimal("100.00"), Decimal("19.00"), Decimal("119.00"))
    assert note.covers_invoice(Decimal("119.00")) and not note.covers_invoice(Decimal("119.01"))
