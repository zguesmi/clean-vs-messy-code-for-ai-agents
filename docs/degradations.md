# Degradations in the messy variant

The messy variant in `variants/small-messy-codebase/` is the clean variant with five degradations applied to its internals. The public API is the same: the package root exports the same names, with the same signatures and dataclass fields. The visible test suite is a byte-identical copy and passes on both variants.

This file lives outside `variants/` because the runner copies the whole variant directory into the run's working copy. The agent must not see it.

## Flat structure

The clean variant has 12 modules, one per concept. The messy variant has 3 modules plus `__init__.py`:

- `utils.py` holds the money helpers from `money.py`.
- `models.py` holds the contents of `errors.py`, `customer.py`, `tax.py`, `catalog.py`, `pricing.py`, `line_item.py`, `discounts.py` and the result types from `totals.py`.
- `invoice.py` holds `Invoice`, the totals calculation from `totals.py`, the rules from `payment_terms.py` and `render_invoice` from `render.py`.

`__init__.py` re-exports every public name from these modules and keeps the clean variant's docstring.

## God functions

- `Invoice._calc` in `invoice.py` does the whole totals calculation in one 76-line method: subtotal, tier discount, coupon discount, the split of the net amount over tax categories, and tax per category. In the clean variant this is `calculate_totals` plus four helpers in `totals.py` and calls to `tier_discount` and `Coupon.discount_for`.
- `render_invoice` in `invoice.py` builds the header, the item rows and the summary in one function. In the clean variant the same work is split over eight helper functions in `render.py`.

## Bad names

- Money helpers: `rnd`, `dec`, `fmt` and `pct` replace `round_to_cents`, `to_decimal`, `format_amount` and `_percent`.
- `Invoice` attributes: `_c`, `_dt`, `_num`, `_tt`, `_items` and `_cp` replace `_customer`, `_issue_date`, `_number`, `_tax_table`, `_line_items` and `_coupon`.
- Locals in `Invoice._calc`: `sub`, `r`, `d1`, `d2`, `tl`, `data`, `tmp` and `left`.
- Locals in validation code: `c`, `n`, `s`, `p`, `x`, `m`, `k2` and `cid`.
- `get_discount` returns a rate, not a discount amount.
- Storage attributes `_data` in `TaxTable` and `_items` in `Catalog`.

## Duplication

- The line total `rnd(li.unit_price * li.quantity)` appears in `LineItem.total` and three more times inline: twice in `Invoice._calc` and once in `render_invoice`.
- Tier discount rates are in `get_discount` and again in an if/else chain in `Invoice._calc`.
- Payment terms days are in `Invoice.payment_terms_days` and again in a dict in `Invoice.due_date`.
- The coupon discount rule is in `Coupon.discount_for` and again in `Invoice._calc`.
- The coupon expiry check is in `Coupon.is_expired_on` and again in `Invoice.apply_coupon`.
- The late fee formula is in `Invoice.late_fee_on` and again in `Invoice.amount_due_on`.
- The rate per tax category is in `TaxRates.rate_for` and again in `Invoice._calc`.
- SKU normalization, `.strip().upper()`, is written out in `Product`, `Catalog.get`, `Catalog.__contains__` and `PriceList`. The clean variant has one `normalize_sku` function.
- The jurisdiction key "country-region" is built in `TaxTable.rates_for`, `TaxTable.covers` and `render_invoice`.
- The "is this customer taxed" check is in `Invoice.__init__` and again in `Invoice._calc`.

## Dead code

Nothing calls these:

- In `utils.py`: `to_cents`, `from_cents`, `parse_amount` and `check_positive`.
- In `models.py`: `calc_tax`, which taxes one amount with the rates of an address, the constant `EU_COUNTRIES` and the method `TaxTable._add`.
- In `invoice.py`: the constant `MAX_LINES`, the method `Invoice._get_subtotal` and the function `render_html`.

Dead code follows the current rules. It holds no stale rates or stale behavior.

## What did not change

- No comment is misleading. The docstrings of public classes and methods are the same as in the clean variant. Module docstrings went away with the modules they belonged to.
- Error types, error messages and rounding are the same. Before the commit, a one-off script, not kept in the repo, ran 3,000 random invoices through both variants. It compared every result, error and rendered text. The outputs matched after module paths and object addresses were removed from object reprs.

## The large messy variant

The large messy variant in `variants/large-messy-codebase/` is the large clean variant in `variants/large-clean-codebase/` with the same five degradations. The package root has the same `__all__`, docstring, signatures and dataclass fields. The visible tests are a byte-identical copy of the clean ones and pass.

The application code has 13,544 lines in the `invoicing` package, counted with `wc -l` over every `.py` file. The clean variant has 13,512 lines.

### Flat structure in the large app

The clean variant has 13 subpackages. The messy variant has 7 modules plus `__init__.py`:

- `utils.py` holds `core/money.py`, `core/dates.py` and `core/numbering.py`, and three dead helpers.
- `models.py` holds the errors, customers, catalog, tax tables and rates, discounts, line items, the result types of the totals, and the text layout helpers. The layout helpers sit here, not in `reports.py`, because the invoice text needs them.
- `invoice.py` holds invoices, payment terms, late fees, credit notes, crediting, and the text of invoices and credit notes.
- `orders.py` holds orders, quotes, fulfillment, conversion to invoices, and the order text.
- `subscriptions.py` holds plans, periods, proration, plan changes, renewals and subscriptions.
- `payments.py` holds payments, the ledger, allocation, balances, dunning and the reminder text.
- `reports.py` holds the reports, the CSV export, and the statement and report text.

### Duplicated rules

Each duplicated rule below has 4 copies, one behind each public entry point. A copy is inline code. No shared function holds the rule. A change to one copy changes the result of its entry point and of no other entry point in the list.

The tax on one tax category (R1):

| Copy | Location | Entry point |
|---|---|---|
| R1.1 | `_calc_inv` in `invoice.py`. `Invoice.totals` calls it. | `Invoice.totals` |
| R1.2 | `_credit_inv` in `invoice.py`. `credit_invoice` calls it. | `credit_invoice`, then `CreditNote.totals` |
| R1.3 | `Order.totals` in `orders.py` | `Order.totals` |
| R1.4 | `preview_renewal` in `subscriptions.py` | `Subscription.preview_renewal` |

Every copy also holds its own subtotal, tier discount, coupon discount and tax rate lookup. A credit note that is not made by `credit_invoice` takes its totals from `_calc_inv`. So do `calculate_totals_from_gross` and `Order.shipping_quote`. `net_by_category` in `models.py` uses `split_net` for the split of the net.

The used days of a partial billing period (R2):

| Copy | Location | Entry point |
|---|---|---|
| R2.1 | The cancel branch of `Subscription._chg` in `subscriptions.py` | `Subscription.cancel` |
| R2.2 | The pause branch of `Subscription._chg` | `Subscription.pause` |
| R2.3 | The plan branch of `Subscription._chg` | `Subscription.change_plan` |
| R2.4 | The deferred branch of `_rep` in `reports.py` | `deferred_revenue` |

These functions have their own inline day count too, and no entry point of the table reaches them: `make_plan_change`, `quote_plan_change`, `_qc`, `credit_curve` and `explain_plan_change` in `subscriptions.py`, and `_earned_amount` in `reports.py`.

An invoice is still open (R3):

| Copy | Location | Entry point |
|---|---|---|
| R3.1 | `Ledger.open_invoices` in `payments.py` | `Ledger.open_invoices` |
| R3.2 | The aging branch of `_rep` in `reports.py` | `aging_report` |
| R3.3 | `reminders_due` in `payments.py` | `reminders_due` |
| R3.4 | The statement branch of `_rep` | `customer_statement`, its `open_items` |

Other inline open checks, which no entry point of the table reaches: `aging_detail`, `average_open_age`, `collection_effectiveness_index` and `top_debtors` in `reports.py`, `payment_status`, `is_overdue`, `_apr`, `Ledger.direct_debit_run`, `Ledger._post` (write-off branch), `Ledger.agree_payment_plan` and `Ledger.paid_on` in `payments.py`, and `overdue_renewals` in `subscriptions.py`.

Smaller duplicated rules, carried over and grown:

- The line total `rnd(li.unit_price * li.quantity)` is in `LineItem.total` and in every copy of R1 and in `render_invoice`.
- The tier discount rates are in `TIER_DISCOUNT_RATES` and `get_discount`, and again as an if chain in every copy of R1.
- The coupon discount rule is in `Coupon.discount_for` and again in every copy of R1.
- The coupon expiry check is in `Coupon.is_expired_on` and again in `Invoice.apply_coupon` and `Order.apply_coupon`.
- The payment terms days are in `PAYMENT_TERMS_DAYS` and again in a dict in `Invoice.due_date`.
- The late fee formula is in `late_fee` and again in `Invoice.amount_due_on`.
- The rate per tax category is in `TaxRates.rate_for` and again in every copy of R1.
- SKU normalization is in `normalize_sku` and written out in `Product`, `Catalog.get`, `Catalog.__contains__`, `PriceList`, `Order.quantity_of`, `Order.remove_sku` and `Order._shp`.
- The jurisdiction key is built in `Address.code` and again in `render_invoice`.
- The "is this customer taxed" check is in `tax_rates_for` and again in `Invoice.__init__`, `Order.__init__`, `Subscription.__init__` and every copy of R1.
- The reminder fees are in `REMINDER_FEES` and `reminder_fee`, and again in a table inside `reminders_due`.

### God functions in the large app

Public methods keep their signature and docstring. They call these functions.

- `_calc_inv` (62 lines) in `invoice.py` does the whole totals calculation of an invoice.
- `_credit_inv` (117 lines) in `invoice.py` does the checks, the line copies, the numbering, the totals and the limit check of a credit note. In the clean variant these are `credit_invoice` and four helpers.
- `render_invoice` (57 lines) in `invoice.py` builds the header, the rows, the summary and the conditions in one function.
- `Order.totals` (67 lines) in `orders.py` does the totals of an order.
- `Order._shp` (36 lines) in `orders.py` does `ship`, `ship_available` and `close_backorder`, with the status change. The `Fulfillment` methods with the same names are gone.
- `Subscription._chg` (59 lines) in `subscriptions.py` does cancel, pause, resume and plan change by a kind string.
- `Ledger._post` (59 lines) in `payments.py` records invoices, credit notes, payments, refunds and write-offs by a kind string.
- `_rep` (60 lines) in `reports.py` builds the aging, revenue, deferred revenue, tax and statement reports by a kind string.

### Bad names in the large app

- The money helpers are `rnd`, `dec`, `fmt` and `pct`. They replace `round_to_cents`, `to_decimal`, `format_amount` and `format_percent`. The root still exports `format_amount`.
- Private attributes are short: `_c`, `_dt`, `_num`, `_tt`, `_cp`, `_li`, `_ls`, `_rt`, `_invs`, `_pays`, `_ents` and `_prods`.
- Private helpers are short: `_rem`, `_chk`, `_k1`, `_adj`, `_bl`, `_qc`, `_apr`, `_mo`, `_rec`, `_prev`, `_rbg`, `_stm`, `_docs`, `_agr`, `_cb`, `_npc`, `_nk`, `_cvat`, `_cem`, `_wn`, `_rw` and `_util`.
- The god functions use locals such as `s`, `r`, `d1`, `d2`, `tl`, `data`, `tmp`, `x1` and `z0`.

### Misleading names

These are the traps of the misleading kind. They are bad names, not comments. Their docstrings say what the code does.

- `calc_reminder(inv, on)` in `payments.py` returns the dunning level, 1 to 3. The fees are in a table inside `reminders_due`. In the clean variant this is `dunning_level`. The fee is `reminder_fee(level)`.
- `get_discount(c)` in `models.py` returns the tier discount rate, not an amount. In the clean variant this is `tier_discount_rate`.
- `invoice_total(inv)` in `reports.py` returns the net before tax. In the clean variant this is `net_revenue`.

### Dead functions

Nothing calls these. A coverage run of the visible tests shows zero lines covered in each of them, and a search for the name finds only its definition and, for `validate_order`, a mention in the docstring of `order_problems`. They follow the current rules and hold no stale behavior.

- `renewal_price(subscription, on)` in `subscriptions.py`. The live code is the private method `Subscription._rp(on)`. In the clean variant the live function is `renewal_price` in `subscriptions/renewal.py`.
- `validate_order(order, outstanding=ZERO)` in `orders.py`. The live code is the private method `Order._val(outstanding)`. In the clean variant the live function is `validate_order`.
- `credit_note_total(credit_note)` in `invoice.py`. The live code is `CreditNote.total`.
- `to_cents`, `from_cents` and `check_positive` in `utils.py`.
- `calc_tax` and the method `TaxTable._add` in `models.py`.
- `render_html` and the method `Invoice._get_subtotal` in `invoice.py`.

### What did not change in the large app

- No comment is misleading. Docstrings of public names are the same as in the clean variant. Seven docstrings differ from the clean variant, because they named a function or a single shared place that the messy variant does not have: `calculate_totals_from_gross`, `normalize_sku`, `net_by_category`, `quote_plan_change`, `explain_plan_change`, `credit_curve` and `daily_rate`.
- Error types, error messages and rounding are the same. The visible tests, the five current hidden tests and a probe of the 12 entry points give the same results on both variants.
