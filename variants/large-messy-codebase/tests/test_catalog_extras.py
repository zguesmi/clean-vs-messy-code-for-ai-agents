from datetime import date
from decimal import Decimal

import pytest

from conftest import make_customer
from invoicing import (
    Bundle,
    Catalog,
    CustomerRegistry,
    CustomerTier,
    InvoicingError,
    Invoice,
    LineItem,
    Order,
    PriceList,
    Product,
    Stock,
    group_by_family,
    next_sku,
    sku_suffix,
    tier_benefits,
    tier_ladder,
)

DAY = date(2026, 3, 2)
PEN = Product("PN-01", "Pen", Decimal("1.20"), cost_price=Decimal("0.30"))
NOTEBOOK = Product("NB-01", "Notebook", Decimal("2.50"), cost_price=Decimal("1.00"))


# SKUs


def test_next_sku_follows_the_highest_number_of_the_family():
    assert next_sku("nb", ["NB-01", "NB-07", "PN-09", "NB-A5"]) == "NB-08"


def test_first_sku_of_a_family_ends_in_one():
    assert next_sku("TB", ["NB-01"]) == "TB-01"
    assert next_sku("TB-", []) == "TB-01"


def test_next_sku_takes_a_width():
    assert next_sku("NB", ["NB-099"], width=3) == "NB-100"


@pytest.mark.parametrize("prefix", ["", "A-B", "  "])
def test_next_sku_needs_a_one_word_family(prefix):
    with pytest.raises(ValueError):
        next_sku(prefix, [])


def test_sku_suffix_and_families():
    assert sku_suffix("nb-01") == "01"
    assert sku_suffix("STAMP") == ""
    assert group_by_family(["nb-01", "PN-01", "NB-02"]) == {"NB": ["NB-01", "NB-02"], "PN": ["PN-01"]}


# Product margins


def test_margin_is_price_less_cost():
    assert PEN.margin == Decimal("0.90")
    assert PEN.margin_percent == Decimal("75.00")


def test_margin_is_unknown_without_a_cost():
    product = Product("X-1", "X", Decimal("1.00"))

    assert product.margin is None and product.margin_percent is None


def test_a_product_sold_below_cost_has_a_negative_margin():
    assert Product("X-1", "X", Decimal("1.00"), cost_price=Decimal("2.00")).margin_percent == Decimal("-100.00")


def test_a_free_product_has_no_margin_percent():
    assert Product("X-1", "X", Decimal("0"), cost_price=Decimal("2.00")).margin_percent is None


def test_price_for_margin_gives_the_list_price():
    assert NOTEBOOK.price_for_margin(Decimal("60")) == Decimal("2.50")
    assert NOTEBOOK.price_for_margin(Decimal("0")) == Decimal("1.00")


def test_price_for_margin_needs_a_cost_and_a_margin_below_one_hundred():
    with pytest.raises(ValueError, match="no cost price"):
        Product("X-1", "X", Decimal("1.00")).price_for_margin(Decimal("10"))
    with pytest.raises(ValueError, match="below 100"):
        NOTEBOOK.price_for_margin(Decimal("100"))


def test_cost_price_must_not_be_negative():
    with pytest.raises(ValueError):
        Product("X-1", "X", Decimal("1.00"), cost_price=Decimal("-1"))


def test_weight_in_kilograms():
    assert Product("X-1", "X", Decimal("1.00"), weight_grams=1250).weight_kilograms == Decimal("1.250")


# Bundles


def test_units_available_is_limited_by_the_scarcest_component():
    bundle = Bundle("SET-1", "Desk set", [(NOTEBOOK, 2), (PEN, 1)], Decimal("5.00"))

    assert bundle.units_available({"NB-01": 9, "PN-01": 10}) == 4
    assert bundle.limiting_component({"NB-01": 9, "PN-01": 10}) == "NB-01"
    assert bundle.units_available({"NB-01": 9}) == 0
    assert bundle.limiting_component({"NB-01": 9}) == "PN-01"


def test_bundle_cost_adds_the_component_costs():
    bundle = Bundle("SET-1", "Desk set", [(NOTEBOOK, 2), (PEN, 1)], Decimal("5.00"))

    assert bundle.cost_price == Decimal("2.30")
    assert bundle.as_product().margin == Decimal("2.70")


def test_bundle_cost_is_unknown_when_a_component_has_no_cost():
    bundle = Bundle("SET-1", "Desk set", [(NOTEBOOK, 1), (Product("X-1", "X", Decimal("1.00")), 1)], Decimal("3.00"))

    assert bundle.cost_price is None


def test_bundle_with_discount_prices_from_the_components():
    bundle = Bundle.with_discount("SET-1", "Desk set", [(NOTEBOOK, 2), (PEN, 1)], Decimal("10"))

    assert bundle.unit_price == Decimal("5.58")
    assert bundle.discount_percent == Decimal("10.00")


def test_bundle_discount_must_be_a_percentage():
    with pytest.raises(ValueError):
        Bundle.with_discount("SET-1", "Desk set", [(NOTEBOOK, 1)], Decimal("101"))


# Stock


def test_receiving_adds_to_the_units_on_hand():
    stock = Stock({"pn-01": 10})
    stock.receive("PN-01", 5)

    assert (stock.on_hand("PN-01"), stock.available("pn-01")) == (15, 15)


def test_reserved_units_are_not_available():
    stock = Stock({"PN-01": 10})
    stock.reserve("PN-01", 4)

    assert (stock.on_hand("PN-01"), stock.reserved("PN-01"), stock.available("PN-01")) == (10, 4, 6)


def test_reserving_more_than_is_available_is_an_error():
    stock = Stock({"PN-01": 10})
    stock.reserve("PN-01", 8)

    with pytest.raises(InvoicingError, match="only 2 available"):
        stock.reserve("PN-01", 3)


def test_release_gives_reserved_units_back():
    stock = Stock({"PN-01": 10})
    stock.reserve("PN-01", 4)

    stock.release("PN-01", 4)

    assert stock.available("PN-01") == 10
    with pytest.raises(InvoicingError):
        stock.release("PN-01", 1)


def test_ship_takes_reserved_units_out():
    stock = Stock({"PN-01": 10})
    stock.reserve("PN-01", 4)

    stock.ship("PN-01", 3)

    assert (stock.on_hand("PN-01"), stock.reserved("PN-01")) == (7, 1)


def test_ship_needs_reserved_units():
    with pytest.raises(InvoicingError):
        Stock({"PN-01": 10}).ship("PN-01", 1)


def test_take_needs_available_units():
    stock = Stock({"PN-01": 5})
    stock.take("PN-01", 5)

    assert stock.on_hand("PN-01") == 0
    with pytest.raises(InvoicingError):
        stock.take("PN-01", 1)


@pytest.mark.parametrize("quantity", [0, -1])
def test_stock_quantities_must_be_positive(quantity):
    with pytest.raises(ValueError):
        Stock().receive("PN-01", quantity)


def test_stock_quantities_must_be_whole_numbers():
    with pytest.raises(TypeError):
        Stock().receive("PN-01", 1.5)


def test_available_units_are_sorted_and_leave_out_empty_skus():
    stock = Stock({"PN-01": 3, "AA-01": 2, "ZZ-01": 1})
    stock.reserve("ZZ-01", 1)

    assert stock.available_units() == {"AA-01": 2, "PN-01": 3}


def test_low_stock_lists_skus_at_or_below_their_reorder_level():
    stock = Stock({"A": 5, "B": 6, "C": 1}, reorder_levels={"A": 5, "B": 5})

    assert stock.low_stock() == {"A": 5}


def test_reorder_quantities_fill_up_to_the_target():
    stock = Stock({"A": 2, "B": 1}, reorder_levels={"A": 5, "B": 5})

    assert stock.reorder_quantities({"A": 20, "C": 9}) == {"A": 18}


def test_order_ships_from_stock_and_takes_units_out():
    stock = Stock({"CH-01": 3, "DK-01": 10})
    order = Order(make_customer(tax_exempt=True), order_date=DAY)
    order.add(LineItem("Chair", Decimal("10.00"), 5, sku="CH-01"))
    order.confirm()

    shipments = order.ship_from_stock(stock, DAY)

    assert [(s.sku, s.quantity) for s in shipments] == [("CH-01", 3)]
    assert stock.on_hand("CH-01") == 0
    assert order.backorder == {"CH-01": 2}


def test_order_does_not_ship_reserved_units_of_other_orders():
    stock = Stock({"CH-01": 3})
    stock.reserve("CH-01", 3)
    order = Order(make_customer(tax_exempt=True), order_date=DAY)
    order.add(LineItem("Chair", Decimal("10.00"), 1, sku="CH-01"))
    order.confirm()

    assert order.ship_from_stock(stock, DAY) == ()


# Price lists


def test_price_list_lists_its_skus():
    prices = PriceList({"pn-01": Decimal("1.00")}, breaks={"NB-01": [(5, Decimal("2.00"))]})

    assert prices.skus() == ("NB-01", "PN-01")
    assert len(prices) == 2


def test_merged_price_lists_take_the_lower_price():
    first = PriceList({"PN-01": Decimal("1.00"), "NB-01": Decimal("2.40")})
    second = PriceList({"PN-01": Decimal("0.90")}, breaks={"NB-01": [(5, Decimal("2.00"))]})

    merged = first.merged_with(second)

    assert merged.price_for(PEN) == Decimal("0.90")
    assert merged.price_for(NOTEBOOK) == Decimal("2.40")
    assert merged.price_for(NOTEBOOK, quantity=5) == Decimal("2.00")


def test_merged_price_lists_are_valid_where_both_are_valid():
    first = PriceList({}, valid_from=date(2026, 1, 1), valid_until=date(2026, 12, 31))
    second = PriceList({}, valid_from=date(2026, 3, 1))

    merged = first.merged_with(second)

    assert not merged.is_valid_on(date(2026, 2, 28))
    assert merged.is_valid_on(date(2026, 3, 1))
    assert not merged.is_valid_on(date(2027, 1, 1))


def test_savings_table_lists_products_with_a_saving():
    prices = PriceList({"PN-01": Decimal("1.00")})

    assert prices.savings_table([PEN, NOTEBOOK]) == {"PN-01": Decimal("0.20")}


# Customers


def test_credit_review_cuts_the_limit_of_a_customer_with_overdue_invoices():
    from invoicing import review_credit_limit

    review = review_credit_limit(make_customer(), settled_invoices=10, average_days_to_pay=Decimal("12.0"), overdue_total=Decimal("40.00"))

    assert (review.action, review.current_limit, review.suggested_limit) == ("cut", Decimal("1000.00"), Decimal("500.00"))
    assert "40.00 is overdue" in review.reason


def test_credit_review_raises_the_limit_of_a_reliable_customer():
    from invoicing import review_credit_limit

    review = review_credit_limit(make_customer(), settled_invoices=6, average_days_to_pay=Decimal("25.0"), overdue_total=Decimal("0.00"))

    assert (review.action, review.suggested_limit) == ("raise", Decimal("1250.00"))


@pytest.mark.parametrize(
    "settled, days, reason",
    [(5, "10.0", "too little"), (6, None, "too little"), (6, "41.0", "pays in 41.0 days")],
)
def test_credit_review_keeps_the_limit_without_a_clear_case(settled, days, reason):
    from invoicing import review_credit_limit

    review = review_credit_limit(
        make_customer(), settled_invoices=settled, average_days_to_pay=None if days is None else Decimal(days), overdue_total=Decimal("0.00")
    )

    assert review.action == "keep" and review.suggested_limit == review.current_limit
    assert reason in review.reason


def test_credit_review_from_the_ledger():
    from invoicing import credit_review
    from ledger_helpers import ACME, ledger_with, make_invoice, make_payment

    invoices = [make_invoice(f"INV-{n}", "10.00", issue_date=date(2026, 1, n)) for n in range(1, 7)]
    ledger = ledger_with(*invoices)
    for n in range(1, 7):
        ledger.record_payment(make_payment("10.00", date(2026, 1, n + 10)))

    review = credit_review(ledger, ACME, date(2026, 3, 1))

    assert review.action == "raise"


def test_customer_helpers():
    from invoicing import Address, Customer

    customer = Customer("C-1", "Acme Trading Ltd", Address("DE", street="Hauptstr. 1", city="Berlin", postal_code="10115"), email="a@acme.example", vat_id="DE123456789")

    assert customer.is_business
    assert customer.short_name == "Acme"
    assert customer.initials == "ATL"
    assert customer.contact_line() == "Acme Trading Ltd | a@acme.example | Hauptstr. 1, 10115 Berlin, DE"
    assert customer.with_email("").email == ""
    assert Customer("C-2", "Extraordinarilylongname GmbH", Address("DE")).short_name == "Extraordina."


def test_registry_rows_round_trip():
    from invoicing import Address, Customer

    registry = CustomerRegistry(
        [
            Customer("C-1", "Acme", Address("DE", "by", "Hauptstr. 1", "Munich", "80331"), CustomerTier.GOLD, True, Decimal("2500.00"), "a@acme.example", "DE123456789"),
            Customer("C-2", "Beta", Address("FR")),
        ]
    )

    result = CustomerRegistry.from_rows(registry.export_rows())

    assert result.errors == ()
    assert list(result.registry) == list(registry)


def test_registry_countries_and_businesses():
    from invoicing import Address, Customer

    registry = CustomerRegistry(
        [Customer("C-1", "A", Address("DE"), vat_id="DE123456789"), Customer("C-2", "B", Address("FR")), Customer("C-3", "C", Address("DE"))]
    )

    assert registry.countries() == {"DE": 2, "FR": 1}
    assert [c.customer_id for c in registry.businesses()] == ["C-1"]


def test_address_one_line():
    from invoicing import Address

    assert Address("DE", city="Berlin", postal_code="10115").one_line() == "10115 Berlin, DE"


# Tiers


def test_tier_benefits_and_ladder():
    assert tier_benefits(CustomerTier.GOLD) == "10% discount, 60 days to pay, credit limit 20000.00"
    assert tier_benefits(CustomerTier.STANDARD) == "0% discount, 30 days to pay, credit limit 1000.00"
    assert tier_ladder() == (
        (CustomerTier.STANDARD, Decimal("0.00")),
        (CustomerTier.SILVER, Decimal("5000.00")),
        (CustomerTier.GOLD, Decimal("20000.00")),
    )


# Lines


def test_largest_line_of_an_invoice_and_an_order():
    invoice = Invoice(issue_date=DAY)
    assert invoice.largest_line is None
    invoice.add(LineItem("Small", Decimal("5.00"), 1))
    invoice.add(LineItem("Big", Decimal("50.00"), 1))
    invoice.add(LineItem("Also big", Decimal("50.00"), 1))

    assert invoice.largest_line.description == "Big"


def test_update_quantity_keeps_the_position_of_the_line():
    order = Order(make_customer(tax_exempt=True), order_date=DAY)
    order.add(LineItem("A", Decimal("1.00"), 1, sku="A-1"))
    order.add(LineItem("B", Decimal("1.00"), 1, sku="B-1"))

    order.update_quantity("A-1", 4)

    assert [(line.description, line.quantity) for line in order.line_items] == [("A", 4), ("B", 1)]
    assert order.largest_line.description == "A"


def test_line_helpers():
    line = LineItem("Chair", Decimal("100.00"), 3, sku="CH-01")

    assert line.describe() == "3 x Chair at 100.00"
    assert line.same_goods(line.with_quantity(9))
    assert not line.same_goods(line.with_unit_price(Decimal("99.00")))
    assert not line.is_free
    assert LineItem("Sample", Decimal("0"), 1).is_free
