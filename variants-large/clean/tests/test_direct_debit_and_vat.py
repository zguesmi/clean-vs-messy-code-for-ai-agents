from datetime import date
from decimal import Decimal

import pytest

from invoicing import (
    Address,
    Customer,
    DirectDebitMandate,
    PaymentMethod,
    format_iban,
    is_valid_iban,
    normalize_iban,
)
from ledger_helpers import ACME, BETA, ledger_with, make_invoice

GERMAN = "DE89 3704 0044 0532 0130 00"


@pytest.mark.parametrize(
    "iban",
    [GERMAN, "gb82west12345698765432", "FR1420041010050500013M02606", "NL91 ABNA 0417 1643 00", "CH93 0076 2011 6238 5295 7", "AT61 1904 3002 3457 3201"],
)
def test_valid_ibans(iban):
    assert is_valid_iban(iban)


@pytest.mark.parametrize(
    "iban",
    ["", "DE89", "DE89 3704 0044 0532 0130 01", "DE89 3704 0044 0532 0130", "1234567890123456", "DE8A370400440532013000", "DE89 3704 0044 0532 0130 0!"],
)
def test_invalid_ibans(iban):
    assert not is_valid_iban(iban)


def test_iban_is_stored_without_spaces_and_printed_in_groups():
    assert normalize_iban(" de89 3704 0044 ") == "DE8937040044"
    assert format_iban("de89370400440532013000") == GERMAN
    with pytest.raises(ValueError):
        format_iban("DE00 0000")


def test_mandate_is_valid_from_signing_until_it_is_revoked():
    mandate = DirectDebitMandate("C-1", GERMAN, date(2026, 3, 1), date(2026, 6, 1))

    assert [mandate.is_valid_on(day) for day in (date(2026, 2, 28), date(2026, 3, 1), date(2026, 5, 31), date(2026, 6, 1))] == [False, True, True, False]
    assert mandate.iban == "DE89370400440532013000"
    assert DirectDebitMandate("C-1", GERMAN, date(2026, 3, 1)).revoke(date(2026, 4, 1)).is_valid_on(date(2026, 4, 1)) is False


@pytest.mark.parametrize(
    "arguments",
    [("", GERMAN, date(2026, 3, 1)), ("C-1", "DE00", date(2026, 3, 1)), ("C-1", GERMAN, date(2026, 3, 1), date(2026, 2, 1)), ("C-1", GERMAN, date(2026, 3, 1), None, Decimal("0"))],
)
def test_bad_mandates_are_rejected(arguments):
    with pytest.raises(ValueError):
        DirectDebitMandate(*arguments)


def test_direct_debit_run_collects_what_is_due_for_customers_with_a_mandate():
    ledger = ledger_with(
        make_invoice("INV-1", "100.00", issue_date=date(2026, 1, 1)),
        make_invoice("INV-2", "50.00", issue_date=date(2026, 1, 15)),
        make_invoice("INV-3", "999.00", issue_date=date(2026, 3, 1)),
        make_invoice("INV-4", "70.00", BETA, issue_date=date(2026, 1, 1)),
    )
    mandates = [DirectDebitMandate("C-1", GERMAN, date(2026, 1, 1))]

    payments = ledger.direct_debit_run(mandates, date(2026, 3, 1))

    assert [(p.customer_id, p.amount, p.method, p.invoice_number) for p in payments] == [
        ("C-1", Decimal("100.00"), PaymentMethod.DIRECT_DEBIT, "INV-1"),
        ("C-1", Decimal("50.00"), PaymentMethod.DIRECT_DEBIT, "INV-2"),
    ]
    assert payments[0].reference == "Direct debit 3000"
    assert ledger.open_amount("INV-1") == Decimal("0.00") and ledger.open_amount("INV-3") == Decimal("999.00")
    assert ledger.open_amount("INV-4") == Decimal("70.00")


def test_direct_debit_respects_the_maximum_and_the_mandate_dates():
    ledger = ledger_with(make_invoice("INV-1", "100.00", issue_date=date(2026, 1, 1)), make_invoice("INV-2", "100.00", BETA, issue_date=date(2026, 1, 1)))
    mandates = [
        DirectDebitMandate("C-1", GERMAN, date(2026, 1, 1), max_amount=Decimal("60.00")),
        DirectDebitMandate("C-2", GERMAN, date(2026, 6, 1)),
    ]

    payments = ledger.direct_debit_run(mandates, date(2026, 3, 1))

    assert [(p.customer_id, p.amount) for p in payments] == [("C-1", Decimal("60.00"))]
    assert ledger.open_amount("INV-1") == Decimal("40.00")


def test_direct_debit_leaves_out_disputed_invoices_and_collects_nothing_twice():
    ledger = ledger_with(make_invoice("INV-1", "100.00", issue_date=date(2026, 1, 1)), make_invoice("INV-2", "40.00", issue_date=date(2026, 1, 1)))
    ledger.dispute("INV-1", date(2026, 2, 1), "Damaged")
    mandates = [DirectDebitMandate("C-1", GERMAN, date(2026, 1, 1))]

    assert [p.amount for p in ledger.direct_debit_run(mandates, date(2026, 3, 1))] == [Decimal("40.00")]
    assert ledger.direct_debit_run(mandates, date(2026, 3, 1)) == ()


@pytest.mark.parametrize(
    "country, vat_id",
    [("DE", "DE123456789"), ("AT", "ATU12345678"), ("NL", "NL123456789B01"), ("FR", "FR12345678901"), ("FR", "FRAB123456789"), ("IT", "IT12345678901"), ("GB", "GB123456789"), ("SE", "SE123456789012"), ("XX", "XX1234")],
)
def test_vat_ids_that_follow_the_format_of_their_country(country, vat_id):
    assert Customer("C-1", "Acme", Address("DE"), vat_id=vat_id).vat_country == country


@pytest.mark.parametrize("vat_id", ["DE12345678", "DE1234567890", "DEABCDEFGHI", "ATA12345678", "NL123456789B1", "IT123", "SE12345678901", "PL123456789"])
def test_vat_ids_with_the_wrong_format_for_their_country_are_rejected(vat_id):
    with pytest.raises(ValueError, match="not a VAT ID"):
        Customer("C-1", "Acme", Address("DE"), vat_id=vat_id)
