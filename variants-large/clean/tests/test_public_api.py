import dataclasses
import inspect

import pytest

import invoicing

PUBLIC_NAMES = {
    "AddOn",
    "Address",
    "AgingReport",
    "AgingRow",
    "Allocation",
    "AllocationStrategy",
    "BillingPeriod",
    "Bundle",
    "Catalog",
    "Coupon",
    "CouponBook",
    "CouponError",
    "CreditCheck",
    "CreditLimitError",
    "CreditNote",
    "CreditNoteError",
    "Customer",
    "CustomerRegistry",
    "CustomerTier",
    "DEFAULT_SHIPPING_RATES",
    "DEFAULT_TAX_TABLE",
    "DuplicateProductError",
    "ImportResult",
    "Installment",
    "Invoice",
    "InvoiceError",
    "InvoiceStatus",
    "InvoiceTotals",
    "InvoicingError",
    "LateFeePolicy",
    "Ledger",
    "LedgerEvent",
    "LineItem",
    "Order",
    "OrderError",
    "OrderStatus",
    "Payment",
    "PaymentError",
    "PaymentMethod",
    "PaymentTerms",
    "Plan",
    "PlanChange",
    "PriceChange",
    "PriceList",
    "Product",
    "Refund",
    "Reminder",
    "ReportPeriod",
    "RevenueReport",
    "RevenueRow",
    "RowError",
    "ScheduledRenewal",
    "Shipment",
    "ShippingRates",
    "Statement",
    "StatementEntry",
    "Subscription",
    "SubscriptionError",
    "SubscriptionStatus",
    "TaxCategory",
    "TaxLine",
    "TaxRates",
    "TaxReport",
    "TaxReportRow",
    "TaxTable",
    "TaxTreatment",
    "UnknownJurisdictionError",
    "UnknownProductError",
    "WriteOff",
    "add_business_days",
    "add_months",
    "aging_report",
    "allocate_amount",
    "collections_candidates",
    "credit_invoice",
    "customer_statement",
    "deferred_revenue",
    "month_period",
    "parse_amount",
    "quarter_period",
    "reminder_schedule",
    "reminders_due",
    "render_aging_report",
    "render_credit_note",
    "render_invoice",
    "render_reminder",
    "render_statement",
    "report_to_csv",
    "revenue_report",
    "spend_to_next_tier",
    "split_amount",
    "tax_report",
    "tax_treatment",
    "tier_for_spend",
    "total_fees",
}


def test_package_exports_exactly_the_public_api():
    assert set(invoicing.__all__) == PUBLIC_NAMES


def test_every_public_name_is_importable_from_the_package_root():
    for name in PUBLIC_NAMES:
        assert getattr(invoicing, name) is not None


def test_every_error_is_a_value_error():
    for error in (
        invoicing.CouponError,
        invoicing.DuplicateProductError,
        invoicing.UnknownJurisdictionError,
        invoicing.UnknownProductError,
    ):
        assert issubclass(error, invoicing.InvoicingError)
        assert issubclass(error, ValueError)


@pytest.mark.parametrize(
    "callable_name, parameters",
    [
        ("Address", ["country", "region"]),
        ("Customer", ["customer_id", "name", "address", "tier", "tax_exempt", "credit_limit"]),
        ("Product", ["sku", "name", "unit_price", "tax_category"]),
        ("Catalog", ["products"]),
        ("PriceList", ["prices_by_sku"]),
        ("LineItem", ["description", "unit_price", "quantity", "tax_category", "sku"]),
        ("Coupon", ["code", "percent_off", "amount_off", "minimum_subtotal", "expires_on"]),
        ("TaxRates", ["standard", "reduced"]),
        ("TaxTable", ["rates_by_jurisdiction"]),
        ("Invoice", ["customer", "issue_date", "number", "tax_table"]),
        ("render_invoice", ["invoice"]),
    ],
)
def test_public_callables_keep_their_parameter_names(callable_name, parameters):
    signature = inspect.signature(getattr(invoicing, callable_name))

    # New optional parameters may follow the current ones. The current ones keep their place.
    assert list(signature.parameters)[: len(parameters)] == parameters


@pytest.mark.parametrize(
    "method_name, parameters",
    [
        ("add", ["self", "line_item"]),
        ("add_product", ["self", "product", "quantity", "price_list"]),
        ("remove", ["self", "line_item"]),
        ("apply_coupon", ["self", "coupon"]),
        ("remove_coupon", ["self"]),
        ("is_overdue_on", ["self", "day"]),
        ("late_fee_on", ["self", "day"]),
        ("amount_due_on", ["self", "day"]),
    ],
)
def test_invoice_methods_keep_their_parameter_names(method_name, parameters):
    signature = inspect.signature(getattr(invoicing.Invoice, method_name))

    assert list(signature.parameters)[: len(parameters)] == parameters


def test_totals_types_keep_their_fields():
    assert [field.name for field in dataclasses.fields(invoicing.InvoiceTotals)] == [
        "subtotal", "tier_discount", "coupon_discount", "tax_lines",
    ]
    assert [field.name for field in dataclasses.fields(invoicing.TaxLine)] == [
        "category", "rate", "taxable_amount", "tax",
    ]
