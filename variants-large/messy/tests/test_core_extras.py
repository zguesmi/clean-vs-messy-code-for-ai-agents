from datetime import date

import pytest

import invoicing
from invoicing import (
    ALL_ERRORS,
    CouponError,
    InvoicingError,
    OrderError,
    PaymentError,
    ReportPeriod,
    UnknownProductError,
    business_days_in,
    days_of,
    days_until,
    describe_error,
    error_code,
    error_codes,
    fiscal_year_of,
    fiscal_year_period,
    is_leap_year,
    last_business_day_of_month,
    months_between,
    previous_business_day,
    quarter_label,
    quarter_of,
    year_period,
)


@pytest.mark.parametrize(
    "error, code",
    [
        (CouponError("x"), "coupon"),
        (OrderError("x"), "order"),
        (PaymentError("x"), "payment"),
        (UnknownProductError("x"), "unknown_product"),
        (InvoicingError("x"), "invoicing"),
        (ValueError("x"), "invalid_value"),
        (TypeError("x"), "invalid_type"),
        (RuntimeError("x"), "unexpected"),
    ],
)
def test_error_code_names_the_kind_of_error(error, code):
    assert error_code(error) == code


def test_every_library_error_has_its_own_code():
    codes = error_codes()

    assert len(codes) == len(ALL_ERRORS)
    assert all(issubclass(error, InvoicingError) for error in codes.values())
    assert all(error.code == code for code, error in codes.items())


def test_describe_error_joins_code_and_message():
    assert describe_error(CouponError("coupon SAVE expired")) == "coupon: coupon SAVE expired"
    assert describe_error(UnknownProductError("no product with SKU X")) == "unknown_product: no product with SKU X"


def test_every_error_listed_in_the_module_is_exported_by_the_hierarchy():
    for name in invoicing.__all__:
        value = getattr(invoicing, name)
        if isinstance(value, type) and name.endswith("Error") and issubclass(value, InvoicingError):
            assert value in ALL_ERRORS


@pytest.mark.parametrize("year, leap", [(2024, True), (2026, False), (1900, False), (2000, True)])
def test_leap_years(year, leap):
    assert is_leap_year(year) is leap


@pytest.mark.parametrize("day, quarter", [(date(2026, 1, 1), 1), (date(2026, 3, 31), 1), (date(2026, 4, 1), 2), (date(2026, 12, 31), 4)])
def test_quarter_of(day, quarter):
    assert quarter_of(day) == quarter
    assert quarter_label(day) == f"2026-Q{quarter}"


def test_year_period_covers_the_calendar_year():
    assert year_period(2028) == ReportPeriod(date(2028, 1, 1), date(2028, 12, 31))
    assert year_period(2028).days == 366


def test_fiscal_year_starts_in_the_given_month():
    assert fiscal_year_period(2026) == ReportPeriod(date(2026, 4, 1), date(2027, 3, 31))
    assert fiscal_year_period(2026, 1) == year_period(2026)
    assert fiscal_year_period(2027, 7).end == date(2028, 6, 30)


def test_fiscal_year_needs_a_real_month():
    with pytest.raises(ValueError):
        fiscal_year_period(2026, 13)


@pytest.mark.parametrize("day, year", [(date(2026, 3, 31), 2025), (date(2026, 4, 1), 2026), (date(2026, 12, 1), 2026)])
def test_fiscal_year_of_a_day(day, year):
    assert fiscal_year_of(day) == year


def test_days_until_never_goes_below_zero():
    assert days_until(date(2026, 3, 1), date(2026, 3, 11)) == 10
    assert days_until(date(2026, 3, 11), date(2026, 3, 1)) == 0


def test_previous_business_day_skips_the_weekend():
    assert previous_business_day(date(2026, 3, 9)) == date(2026, 3, 6)
    assert previous_business_day(date(2026, 3, 10)) == date(2026, 3, 9)


def test_last_business_day_of_month():
    assert last_business_day_of_month(date(2026, 1, 10)) == date(2026, 1, 30)
    assert last_business_day_of_month(date(2026, 3, 10)) == date(2026, 3, 31)


def test_days_of_and_business_days_in_a_period():
    week = ReportPeriod(date(2026, 3, 2), date(2026, 3, 8))

    assert len(days_of(week)) == 7
    assert days_of(week)[0] == date(2026, 3, 2)
    assert business_days_in(week) == 5


@pytest.mark.parametrize(
    "start, end, months",
    [
        (date(2026, 1, 31), date(2026, 2, 28), 1),
        (date(2026, 1, 31), date(2026, 3, 31), 2),
        (date(2026, 1, 15), date(2026, 2, 10), 0),
        (date(2026, 1, 15), date(2026, 2, 15), 1),
        (date(2026, 3, 15), date(2026, 1, 15), -2),
        (date(2026, 3, 15), date(2026, 3, 15), 0),
    ],
)
def test_months_between(start, end, months):
    assert months_between(start, end) == months
