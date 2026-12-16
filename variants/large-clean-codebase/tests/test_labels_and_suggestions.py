from datetime import date
from decimal import Decimal

import pytest

from conftest import make_customer
from invoicing import Address, BillingPeriod, LineItem, Order, Plan, PlanCatalog, suggest_sku
from ledger_helpers import ACME, BETA, ledger_with, make_invoice


def test_mailing_label_is_in_upper_case_without_empty_lines():
    address = Address("DE", street="Hauptstr. 1", city="Berlin", postal_code="10115")

    assert address.label(" Acme Ltd ") == ("ACME LTD", "HAUPTSTR. 1", "10115 BERLIN", "DE")
    assert Address("FR").label("") == ("FR",)


@pytest.mark.parametrize(
    "name, existing, sku",
    [("Notebook A5", ["NB-01", "NO-04"], "NO-05"), ("Pen", [], "PE-01"), ("X", ["X-09"], "X-10"), ("3 pack Pens", [], "PA-01"), ("  gum  ", ["GU-01", "GU-02"], "GU-03")],
)
def test_suggest_sku_takes_the_first_letters_of_the_name(name, existing, sku):
    assert suggest_sku(name, existing) == sku


def test_suggest_sku_needs_letters():
    with pytest.raises(ValueError):
        suggest_sku("123 456", [])


def test_problem_counts_of_an_order():
    order = Order(make_customer(tax_exempt=True), order_date=date(2026, 3, 2))
    order.add(LineItem("Gift", Decimal("0.00"), 1, sku="GF-01"))
    order.add(LineItem("Plain", Decimal("5.00"), 1))

    assert order.problem_counts() == {"error": 1, "warning": 1}
    assert Order(make_customer(), order_date=date(2026, 3, 2)).problem_counts() == {"error": 1, "warning": 0}


PLANS = PlanCatalog(
    [
        Plan("BASIC", "Basic", Decimal("10.00")),
        Plan("TEAM", "Team", Decimal("40.00"), included_seats=5, extra_seat_price=Decimal("6.00")),
        Plan("PRO", "Pro", Decimal("90.00"), included_seats=20, extra_seat_price=Decimal("4.00")),
        Plan("YR", "Yearly", Decimal("400.00"), BillingPeriod.YEARLY, included_seats=20),
    ]
)


def test_recommend_gives_the_dearest_plan_within_the_budget():
    assert PLANS.recommend(5, Decimal("45.00")).code == "TEAM"
    assert PLANS.recommend(5, Decimal("100.00")).code == "PRO"
    assert PLANS.recommend(1, Decimal("15.00")).code == "BASIC"
    assert PLANS.recommend(30, Decimal("140.00")).code == "PRO"


def test_recommend_has_no_plan_when_the_budget_is_too_small_or_the_period_is_empty():
    assert PLANS.recommend(1, Decimal("5.00")) is None
    assert PLANS.recommend(1, Decimal("999.00"), BillingPeriod.YEARLY).code == "YR"
    assert PlanCatalog().recommend(1, Decimal("999.00")) is None


def test_oldest_and_largest_open_invoice():
    ledger = ledger_with(
        make_invoice("INV-1", "10.00", ACME, issue_date=date(2026, 1, 1)),
        make_invoice("INV-2", "90.00", ACME, issue_date=date(2026, 2, 1)),
        make_invoice("INV-3", "90.00", BETA, issue_date=date(2026, 3, 1)),
    )

    assert ledger.oldest_open_invoice().number == "INV-1"
    assert ledger.largest_open_invoice().number == "INV-2"
    assert ledger.largest_open_invoice("C-2").number == "INV-3"
    assert ledger.oldest_open_invoice("C-9") is None
    assert ledger_with().largest_open_invoice() is None
