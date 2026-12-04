import dataclasses
import inspect

import pytest

import invoicing

PUBLIC_NAMES = {
    "AccountSummary",
    "AddOn",
    "Address",
    "AgingDetail",
    "AgingReport",
    "AgingRow",
    "Allocation",
    "AllocationStrategy",
    "BacklogRow",
    "BillingPeriod",
    "Bundle",
    "CashReport",
    "CashRow",
    "Catalog",
    "Coupon",
    "CouponBook",
    "CouponError",
    "CreditCheck",
    "CreditLimitError",
    "CreditNote",
    "CreditNoteError",
    "CreditReason",
    "CreditSummary",
    "Customer",
    "CustomerRegistry",
    "CustomerRevenue",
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
    "LineNet",
    "OpenItem",
    "Order",
    "OrderError",
    "OrderStatus",
    "Payment",
    "PaymentError",
    "PaymentMethod",
    "PaymentTerms",
    "PeriodRevenue",
    "Plan",
    "PlanChange",
    "PlanRecurringRevenue",
    "PriceChange",
    "PriceList",
    "Product",
    "Refund",
    "Reminder",
    "ReportPeriod",
    "RevenueReport",
    "RevenueRow",
    "ReverseChargeRow",
    "RowError",
    "ScheduledRenewal",
    "Shipment",
    "ShippingRates",
    "SkuRevenue",
    "Statement",
    "StatementEntry",
    "Subscription",
    "SubscriptionError",
    "SubscriptionStatus",
    "SubscriptionSummary",
    "TaxCategory",
    "TaxLine",
    "TaxRates",
    "TaxReport",
    "TaxReportRow",
    "TaxTable",
    "TaxTreatment",
    "TierRecommendation",
    "TotalsDifference",
    "UnknownJurisdictionError",
    "UnknownProductError",
    "WriteOff",
    "account_summary",
    "add_business_days",
    "add_months",
    "aging_detail",
    "aging_report",
    "allocate_amount",
    "cash_report",
    "churn_rate",
    "collections_candidates",
    "compare_totals",
    "credit_bundle_component",
    "credit_invoice",
    "credit_price_difference",
    "credit_shipping",
    "credit_summary",
    "customer_statement",
    "customers_at_risk",
    "deferred_revenue",
    "earned_revenue",
    "growth_percent",
    "month_period",
    "monthly_recurring_revenue",
    "net_lines",
    "order_backlog",
    "overdue_share",
    "overdue_total",
    "parse_amount",
    "quarter_period",
    "reminder_schedule",
    "reminders_due",
    "render_account_summary",
    "render_aging_report",
    "render_cash_report",
    "render_credit_note",
    "render_customer_revenue",
    "render_dunning_run",
    "render_installments",
    "render_invoice",
    "render_ledger_events",
    "render_order",
    "render_period_revenue",
    "render_picking_list",
    "render_reminder",
    "render_reminder_letter",
    "render_revenue_report",
    "render_statement",
    "render_subscription_summary",
    "render_tax_report",
    "report_to_csv",
    "revenue_by_customer",
    "revenue_by_month",
    "revenue_by_quarter",
    "revenue_by_sku",
    "revenue_report",
    "reverse_charge_report",
    "spend_to_next_tier",
    "split_amount",
    "subscription_summary",
    "tax_payable",
    "tax_report",
    "tax_report_by_quarter",
    "tax_treatment",
    "tier_for_spend",
    "tier_recommendations",
    "top_customers",
    "total_fees",
    "trailing_revenue",
    "uncredited_lines",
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
