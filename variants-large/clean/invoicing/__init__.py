"""Invoicing library.

The library prices goods, bills customers, tracks what they pay and reports
on it. It is pure Python with no dependencies. Money is Decimal, never float.
Everything below is importable from this package.

Customers and products
----------------------
Customer, Address and CustomerRegistry describe who is billed. A customer has
a tier (CustomerTier) that sets the discount, the payment terms and the credit
limit. Product, Catalog, Bundle, PriceList and Stock describe what is sold.
SKUs are stored trimmed and in upper case, so lookups ignore case.

Pricing and tax
---------------
LineItem is one line of any document. InvoiceTotals is the result of the one
totals calculation: the line total, the tier discount, the coupon and then the
tax on what is left. TaxTable holds tax rates by jurisdiction, with rate
changes over time and a reverse charge rule for sales to businesses in other
EU countries. DEFAULT_TAX_TABLE ships sample rates for Europe and the United
States. They are sample figures, not tax advice. Coupon and CouponBook cover
promotion codes.

Documents
---------
Invoice is the bill. It is a draft until finalize() issues it, and void() can
cancel an issued invoice. PaymentTerms, LateFeePolicy and the installment plan
decide when and how it is paid. CreditNote and credit_invoice give money back,
in whole or in part, and credit_price_difference, credit_bundle_component and
credit_shipping cover the other reasons. Order holds what a customer wants to
buy: it is confirmed, shipped in parts, and invoiced for what shipped. Quote is
an offer that becomes an order when the customer accepts it.

Subscriptions
-------------
Plan, AddOn and Subscription bill a customer every month or year. A
subscription has seats, add-ons, a trial, a coupon, and a fixed term if wanted.
cancel(), pause() and change_plan() end the paid period early and give the
unused days back as credit. renew() bills a period and preview_renewal() shows
what it would cost.

Payments and collection
-----------------------
Ledger keeps invoices, credit notes, payments, refunds and write-offs of all
customers. It spreads payments over open invoices, keeps an audit trail, and
can close the books up to a day. reminders_due() and send_reminders() give the
dunning reminders. Payment plans and disputes pause the reminders.

Reports and text
----------------
aging_report, revenue_report, tax_report, customer_statement and the other
reports return plain data. report_to_csv writes them as CSV. The render_
functions write documents and reports as fixed-width text. Invoices also have
Markdown and HTML forms.

Errors
------
Every error is a ValueError and an InvoicingError, with a code.
"""

from invoicing.catalog.bundles import Bundle
from invoicing.catalog.catalog import Catalog, CatalogImport, CatalogRowError, PriceChange, Stock
from invoicing.catalog.sku import group_by_family, next_sku, normalize_sku, sku_prefix, sku_suffix
from invoicing.catalog.price_list import PriceList
from invoicing.catalog.product import Product
from invoicing.core.dates import (
    HolidayCalendar,
    ReportPeriod,
    add_business_days,
    easter_sunday,
    holidays_of,
    add_months,
    business_days_in,
    months_in,
    days_of,
    days_until,
    fiscal_year_of,
    fiscal_year_period,
    is_leap_year,
    last_business_day_of_month,
    month_period,
    months_between,
    previous_business_day,
    quarter_label,
    quarter_of,
    quarter_period,
    year_period,
)
from invoicing.core.errors import (
    ALL_ERRORS,
    error_code,
    error_codes,
    describe_error,
    CouponError,
    CreditLimitError,
    CreditNoteError,
    DuplicateProductError,
    InvoiceError,
    InvoicingError,
    OrderError,
    PaymentError,
    SubscriptionError,
    UnknownJurisdictionError,
    UnknownProductError,
)
from invoicing.credit_notes.credit_note import CreditNote, CreditNoteSummary, CreditReason
from invoicing.credit_notes.crediting import (
    CreditSummary,
    credit_bundle_component,
    credit_invoice,
    credit_price_difference,
    credit_shipping,
    credit_summary,
    uncredited_lines,
)
from invoicing.core.numbering import NumberSequence, format_number
from invoicing.core.money import allocate_amount, average_amount, format_amount, format_amount_for, median_amount, parse_amount, split_amount
from invoicing.customers.address import Address
from invoicing.customers.customer import Customer, CustomerTier
from invoicing.customers.credit_limit import CreditCheck, CreditReview, review_credit_limit, suggest_limit_from_spend
from invoicing.customers.registry import CustomerRegistry, ImportResult, RowError
from invoicing.discounts.coupons import Coupon, CouponBook
from invoicing.discounts.tiers import LoyaltyBook, LoyaltyPolicy, PointsEntry, TierProgress, spend_to_next_tier, tier_benefits, tier_for_spend, tier_ladder, tier_progress
from invoicing.documents.line_item import LineItem
from invoicing.documents.lines import quantities_by_sku
from invoicing.documents.totals import (
    InvoiceTotals,
    LineNet,
    TotalsDifference,
    calculate_totals_from_gross,
    calculation_steps,
    compare_totals,
    net_lines,
    tax_by_category,
    totals_to_dict,
)
from invoicing.invoices.invoice import Installment, Invoice, InvoiceStatus, RecurringInvoice
from invoicing.invoices.late_fees import LateFeePolicy, late_fee_schedule, late_interest
from invoicing.invoices.payment_terms import PAYMENT_TERMS_PRESETS, PaymentTerms
from invoicing.orders.fulfillment import DEFAULT_SHIPPING_RATES, Parcel, Shipment, ShippingRates, shipping_quote, split_into_parcels
from invoicing.orders.conversion import BillingProgress, ShipmentBilling
from invoicing.orders.order import DeliveryPerformance, Order, Quote
from invoicing.orders.status import OrderStatus, QuoteStatus, StatusChange, can_change, next_statuses
from invoicing.orders.validation import OrderProblem
from invoicing.payments.allocation import Allocation, AllocationStrategy, Match, PlannedPayment, Reconciliation
from invoicing.payments.balances import (
    collection_effectiveness,
    credit_utilization,
    days_early,
    days_sales_outstanding,
    is_overdue,
    paid_fraction,
    payment_delay_days,
    payment_status,
    weighted_average_age,
)
from invoicing.payments.dunning import (
    LevelSummary,
    NextReminder,
    Reminder,
    collections_candidates,
    dunning_summary,
    fees_charged,
    next_reminder,
    reminder_channel,
    reminder_history,
    reminder_schedule,
    reminders_due,
    reminders_to_send,
    send_reminders,
    total_fees,
    upcoming_escalations,
)
from invoicing.payments.ledger import Ledger, LedgerEvent, WriteOff
from invoicing.payments.payment import (
    BankImport,
    BankLineError,
    DirectDebitMandate,
    Payment,
    PaymentMethod,
    Refund,
    format_iban,
    is_valid_iban,
    normalize_iban,
    parse_bank_statement,
)
from invoicing.rendering.credit_note_text import (
    render_credit_note,
    render_credit_note_list,
    render_credit_note_with_invoice,
    render_credit_overview,
    render_credit_review,
)
from invoicing.rendering.report_text import (
    render_account_summary,
    render_aging_detail,
    render_aging_report,
    render_cash_report,
    render_customer_revenue,
    render_dashboard,
    render_direct_debit_run,
    render_findings,
    render_invoice_statistics,
    render_ledger_events,
    render_month_end,
    render_mrr_movement,
    render_order_backlog,
    render_payment_behavior,
    render_payment_plan,
    render_reconciliation,
    render_period_revenue,
    render_renewal_forecast,
    render_revenue_chart,
    render_revenue_report,
    render_subscription_summary,
    render_tax_report,
    render_tier_recommendations,
    render_vat_return,
)
from invoicing.rendering.reminder_text import (
    render_dunning_run,
    render_dunning_summary,
    render_next_reminder,
    render_reminder,
    render_reminder_email,
    render_reminder_letter,
)
from invoicing.rendering.statement_text import (
    render_account_history,
    render_full_statement,
    render_payment_receipt,
    render_statement,
    render_statement_letter,
    render_statement_summary,
    render_statements,
)
from invoicing.reporting.aging import Debtor, LedgerFinding, PaymentBehavior, invoice_number_gaps, ledger_findings, average_open_age, collection_effectiveness_index, top_debtors, payment_behavior, AgingDetail, AgingReport, AgingRow, aging_detail, aging_report, customers_at_risk, overdue_share, overdue_total
from invoicing.reporting.csv_export import report_to_csv
from invoicing.reporting.deferred import (
    ForecastMonth,
    MrrMovement,
    PlanRecurringRevenue,
    SubscriptionSummary,
    churn_rate,
    deferred_revenue,
    earned_revenue,
    monthly_recurring_revenue,
    mrr_movement,
    renewal_forecast,
    subscription_summary,
)
from invoicing.reporting.revenue import (
    BacklogRow,
    CashReport,
    CashRow,
    CustomerRevenue,
    Dashboard,
    GroupRevenue,
    InvoiceStatistics,
    PeriodRevenue,
    RevenueReport,
    RevenueRow,
    SkuRevenue,
    TierRecommendation,
    cash_report,
    customer_concentration,
    dashboard,
    growth_percent,
    invoice_statistics,
    order_backlog,
    revenue_by_country,
    revenue_by_customer,
    revenue_by_month,
    revenue_by_quarter,
    revenue_by_sku,
    revenue_by_tier,
    revenue_report,
    tier_recommendations,
    top_customers,
    trailing_revenue,
)
from invoicing.reporting.statement import (
    AccountSummary,
    MonthEnd,
    OpenItem,
    Statement,
    StatementEntry,
    account_summary,
    close_month,
    credit_exposure,
    credit_review,
    customer_statement,
    statement_run,
)
from invoicing.reporting.tax_report import (
    ReverseChargeRow,
    TaxReport,
    ConsumerSalesRow,
    TaxReportRow,
    VatReturn,
    eu_consumer_sales,
    reverse_charge_report,
    tax_payable,
    tax_report,
    tax_report_by_quarter,
    vat_return,
)
from invoicing.rendering.invoice_text import (
    render_installments,
    render_invoice,
    render_invoice_html,
    render_invoice_markdown,
    render_order,
    render_parcels,
    render_picking_list,
    render_quote,
)
from invoicing.subscriptions.changes import ChangeQuote, PlanChange
from invoicing.subscriptions.renewal import ScheduledRenewal, overdue_renewals, renewal_invoices, renewals_due_soon, suspend_overdue
from invoicing.subscriptions.plan import AddOn, BillingPeriod, Plan, PlanCatalog
from invoicing.subscriptions.subscription import Subscription, SubscriptionStatus
from invoicing.tax.calculation import TaxLine, TaxSummary, merge_tax_lines, net_from_gross, tax_from_gross, tax_summary
from invoicing.tax.category import TaxCategory, describe_category, parse_category
from invoicing.tax.jurisdictions import DEFAULT_TAX_TABLE, jurisdiction_name
from invoicing.tax.rates import TaxRates
from invoicing.tax.table import EU_COUNTRIES, TaxTable
from invoicing.tax.taxable import TaxTreatment, explain_treatment, tax_treatment, treatment_counts

__all__ = [
    "ALL_ERRORS",
    "AccountSummary",
    "AddOn",
    "Address",
    "AgingDetail",
    "AgingReport",
    "AgingRow",
    "Allocation",
    "AllocationStrategy",
    "BacklogRow",
    "BankImport",
    "BankLineError",
    "BillingPeriod",
    "BillingProgress",
    "Bundle",
    "CashReport",
    "CashRow",
    "Catalog",
    "CatalogImport",
    "CatalogRowError",
    "ChangeQuote",
    "ConsumerSalesRow",
    "Coupon",
    "CouponBook",
    "CouponError",
    "CreditCheck",
    "CreditLimitError",
    "CreditNote",
    "CreditNoteError",
    "CreditNoteSummary",
    "CreditReason",
    "CreditReview",
    "CreditSummary",
    "Customer",
    "CustomerRegistry",
    "CustomerRevenue",
    "CustomerTier",
    "DEFAULT_SHIPPING_RATES",
    "DEFAULT_TAX_TABLE",
    "Dashboard",
    "Debtor",
    "DeliveryPerformance",
    "DirectDebitMandate",
    "DuplicateProductError",
    "EU_COUNTRIES",
    "ForecastMonth",
    "GroupRevenue",
    "HolidayCalendar",
    "ImportResult",
    "Installment",
    "Invoice",
    "InvoiceError",
    "InvoiceStatistics",
    "InvoiceStatus",
    "InvoiceTotals",
    "InvoicingError",
    "LateFeePolicy",
    "Ledger",
    "LedgerEvent",
    "LedgerFinding",
    "LevelSummary",
    "LineItem",
    "LineNet",
    "LoyaltyBook",
    "LoyaltyPolicy",
    "Match",
    "MonthEnd",
    "MrrMovement",
    "NextReminder",
    "NumberSequence",
    "OpenItem",
    "Order",
    "OrderError",
    "OrderProblem",
    "OrderStatus",
    "PAYMENT_TERMS_PRESETS",
    "Parcel",
    "Payment",
    "PaymentBehavior",
    "PaymentError",
    "PaymentMethod",
    "PaymentTerms",
    "PeriodRevenue",
    "Plan",
    "PlanCatalog",
    "PlanChange",
    "PlanRecurringRevenue",
    "PlannedPayment",
    "PointsEntry",
    "PriceChange",
    "PriceList",
    "Product",
    "Quote",
    "QuoteStatus",
    "Reconciliation",
    "RecurringInvoice",
    "Refund",
    "Reminder",
    "ReportPeriod",
    "RevenueReport",
    "RevenueRow",
    "ReverseChargeRow",
    "RowError",
    "ScheduledRenewal",
    "Shipment",
    "ShipmentBilling",
    "ShippingRates",
    "SkuRevenue",
    "Statement",
    "StatementEntry",
    "StatusChange",
    "Stock",
    "Subscription",
    "SubscriptionError",
    "SubscriptionStatus",
    "SubscriptionSummary",
    "TaxCategory",
    "TaxLine",
    "TaxRates",
    "TaxReport",
    "TaxReportRow",
    "TaxSummary",
    "TaxTable",
    "TaxTreatment",
    "TierProgress",
    "TierRecommendation",
    "TotalsDifference",
    "UnknownJurisdictionError",
    "UnknownProductError",
    "VatReturn",
    "WriteOff",
    "account_summary",
    "add_business_days",
    "add_months",
    "aging_detail",
    "aging_report",
    "allocate_amount",
    "average_amount",
    "average_open_age",
    "business_days_in",
    "calculate_totals_from_gross",
    "calculation_steps",
    "can_change",
    "cash_report",
    "churn_rate",
    "close_month",
    "collection_effectiveness",
    "collection_effectiveness_index",
    "collections_candidates",
    "compare_totals",
    "credit_bundle_component",
    "credit_exposure",
    "credit_invoice",
    "credit_price_difference",
    "credit_review",
    "credit_shipping",
    "credit_summary",
    "credit_utilization",
    "customer_concentration",
    "customer_statement",
    "customers_at_risk",
    "dashboard",
    "days_early",
    "days_of",
    "days_sales_outstanding",
    "days_until",
    "deferred_revenue",
    "describe_category",
    "describe_error",
    "dunning_summary",
    "earned_revenue",
    "easter_sunday",
    "error_code",
    "error_codes",
    "eu_consumer_sales",
    "explain_treatment",
    "fees_charged",
    "fiscal_year_of",
    "fiscal_year_period",
    "format_amount",
    "format_amount_for",
    "format_iban",
    "format_number",
    "group_by_family",
    "growth_percent",
    "holidays_of",
    "invoice_number_gaps",
    "invoice_statistics",
    "is_leap_year",
    "is_overdue",
    "is_valid_iban",
    "jurisdiction_name",
    "last_business_day_of_month",
    "late_fee_schedule",
    "late_interest",
    "ledger_findings",
    "median_amount",
    "merge_tax_lines",
    "month_period",
    "monthly_recurring_revenue",
    "months_between",
    "months_in",
    "mrr_movement",
    "net_from_gross",
    "net_lines",
    "next_reminder",
    "next_sku",
    "next_statuses",
    "normalize_iban",
    "normalize_sku",
    "order_backlog",
    "overdue_renewals",
    "overdue_share",
    "overdue_total",
    "paid_fraction",
    "parse_amount",
    "parse_bank_statement",
    "parse_category",
    "payment_behavior",
    "payment_delay_days",
    "payment_status",
    "previous_business_day",
    "quantities_by_sku",
    "quarter_label",
    "quarter_of",
    "quarter_period",
    "reminder_channel",
    "reminder_history",
    "reminder_schedule",
    "reminders_due",
    "reminders_to_send",
    "render_account_history",
    "render_account_summary",
    "render_aging_detail",
    "render_aging_report",
    "render_cash_report",
    "render_credit_note",
    "render_credit_note_list",
    "render_credit_note_with_invoice",
    "render_credit_overview",
    "render_credit_review",
    "render_customer_revenue",
    "render_dashboard",
    "render_direct_debit_run",
    "render_dunning_run",
    "render_dunning_summary",
    "render_findings",
    "render_full_statement",
    "render_installments",
    "render_invoice",
    "render_invoice_html",
    "render_invoice_markdown",
    "render_invoice_statistics",
    "render_ledger_events",
    "render_month_end",
    "render_mrr_movement",
    "render_next_reminder",
    "render_order",
    "render_order_backlog",
    "render_parcels",
    "render_payment_behavior",
    "render_payment_plan",
    "render_payment_receipt",
    "render_period_revenue",
    "render_picking_list",
    "render_quote",
    "render_reconciliation",
    "render_reminder",
    "render_reminder_email",
    "render_reminder_letter",
    "render_renewal_forecast",
    "render_revenue_chart",
    "render_revenue_report",
    "render_statement",
    "render_statement_letter",
    "render_statement_summary",
    "render_statements",
    "render_subscription_summary",
    "render_tax_report",
    "render_tier_recommendations",
    "render_vat_return",
    "renewal_forecast",
    "renewal_invoices",
    "renewals_due_soon",
    "report_to_csv",
    "revenue_by_country",
    "revenue_by_customer",
    "revenue_by_month",
    "revenue_by_quarter",
    "revenue_by_sku",
    "revenue_by_tier",
    "revenue_report",
    "reverse_charge_report",
    "review_credit_limit",
    "send_reminders",
    "shipping_quote",
    "sku_prefix",
    "sku_suffix",
    "spend_to_next_tier",
    "split_amount",
    "split_into_parcels",
    "statement_run",
    "subscription_summary",
    "suggest_limit_from_spend",
    "suspend_overdue",
    "tax_by_category",
    "tax_from_gross",
    "tax_payable",
    "tax_report",
    "tax_report_by_quarter",
    "tax_summary",
    "tax_treatment",
    "tier_benefits",
    "tier_for_spend",
    "tier_ladder",
    "tier_progress",
    "tier_recommendations",
    "top_customers",
    "top_debtors",
    "total_fees",
    "totals_to_dict",
    "trailing_revenue",
    "treatment_counts",
    "uncredited_lines",
    "upcoming_escalations",
    "vat_return",
    "weighted_average_age",
    "year_period",
]
