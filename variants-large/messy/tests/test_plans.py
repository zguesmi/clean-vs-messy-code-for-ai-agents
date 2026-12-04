from decimal import Decimal

import pytest

from invoicing import BillingPeriod, Plan, TaxCategory


def test_plan_keeps_its_fields():
    plan = Plan("pro", " Pro ", Decimal("30.00"), BillingPeriod.YEARLY, TaxCategory.REDUCED)

    assert plan.code == "PRO"
    assert plan.name == "Pro"
    assert plan.price == Decimal("30.00")
    assert plan.period is BillingPeriod.YEARLY
    assert plan.tax_category is TaxCategory.REDUCED


def test_plan_defaults_to_monthly_billing_at_the_standard_rate():
    plan = Plan("PRO", "Pro", Decimal("30.00"))

    assert plan.period is BillingPeriod.MONTHLY
    assert plan.tax_category is TaxCategory.STANDARD


def test_plan_accepts_an_int_price():
    assert Plan("FREE", "Free", 0).price == Decimal("0")


def test_plan_rejects_an_empty_code():
    with pytest.raises(ValueError):
        Plan("  ", "Pro", Decimal("30.00"))


def test_plan_rejects_an_empty_name():
    with pytest.raises(ValueError):
        Plan("PRO", " ", Decimal("30.00"))


def test_plan_rejects_a_negative_price():
    with pytest.raises(ValueError):
        Plan("PRO", "Pro", Decimal("-1"))


def test_plan_rejects_a_float_price():
    with pytest.raises(TypeError):
        Plan("PRO", "Pro", 30.0)


def test_plans_with_equal_fields_are_equal():
    assert Plan("PRO", "Pro", Decimal("30.00")) == Plan("pro", "Pro", Decimal("30"))


def test_billing_period_has_two_members():
    assert {period.name for period in BillingPeriod} == {"MONTHLY", "YEARLY"}
