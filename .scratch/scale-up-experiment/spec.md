# Spec addendum: large Subject App

Status: ready-for-human (owner review, ticket 12)

This addendum extends `.scratch/clean-code-agent-eval/spec.md`. Every principle of that spec still holds:

- The Subject App is pure Python with no runtime dependencies.
- Both variants expose the same public API at the package root.
- Degradations stay inside the internals.
- No comment is misleading. Dead code follows the current rules.
- Tasks read like user requests and give no file or function hints.
- Hidden Tests call only the public API.

## Why a large Subject App

The first run gave no measurable difference between the variants. All 30 Runs passed. The Clean Variant cost $0.070 per Run and the Messy Variant $0.075. The spread inside one Task was larger than that gap. At 924 lines the agent reads the whole Subject App in a few turns, so names and structure barely matter.

At 10k to 30k lines the agent cannot read everything. It must search. Bad names, god functions, flat structure, duplicated logic and dead code then cost turns and lead to wrong edits.

The owner decided two things:

- The Subject App stays an invoicing library. It grows into orders, credit notes, subscriptions, payments, dunning and reporting.
- The five current Tasks keep working on the large app.

## Target size

### Application code

The target is 15,000 lines per variant, with a tolerance of 10%: 13,500 to 16,500 lines. The count is `wc -l` over every `.py` file of the `invoicing` package, with blank lines and docstrings, as in `results/findings.md`.

The Messy Variant must also stay within 10% of the real line count of the Clean Variant. The first Messy Variant was 7% shorter than the Clean Variant. A larger gap would make size a second variable.

### Visible tests

The visible test suite is counted on its own and is not part of the 15,000. The target is about 8,000 lines. The current suite is 960 lines for 924 lines of code. The large suite can be smaller relative to the code, because many new areas need fewer edge cases than money and tax.

### Why 15,000 and not 10,000 or 30,000

The main measure is cost per Run, so the size is a cost decision.

- The current code has about 35 characters per line. At a rough 4 characters per token, 15,000 lines is about 130,000 tokens. One read of the whole app would cost more input than a full Run on the small app. The agent must search instead of reading everything. That is the effect the experiment needs.
- 10,000 lines is about 90,000 tokens. An agent with a large context window could still read most of it. The result could repeat the first run.
- 30,000 lines doubles the work of tickets 13 and 14. The owner must also review the Clean-to-Messy diff by hand. At 30,000 lines that review is not practical. Cost per Run may also grow with the app size, and the full experiment has 200 Runs.

Cost per Run on the large app is not known. The $0.07 per Run of the first run does not apply. If the agent reads 3 to 10 times more than on the small app, a Run costs about $0.20 to $0.70. The full experiment of 200 Runs then costs about $40 to $140. This is a guess. Ticket 18 measures the real cost on 20 Runs before the full spend.

## Clean Variant module map

The Clean Variant has 13 subpackages and 58 modules. Each module holds one concept. Each subpackage `__init__.py` is empty. The package root `__init__.py` re-exports the public API, as it does today.

Budgets are rough. A module may be 50% over or under its budget if the total stays inside the target.

| Package | Module | Concept | Lines |
|---|---|---|---|
| root | `__init__.py` | Public API re-exports and the API docstring | 350 |
| `core` | `money.py` | Decimal checks, rounding to cents, formatting amounts | 150 |
| `core` | `errors.py` | The error hierarchy, all under `InvoicingError` | 200 |
| `core` | `dates.py` | Adding months, days between dates, report periods | 250 |
| `core` | `numbering.py` | Document number sequences | 100 |
| `customers` | `address.py` | `Address` | 120 |
| `customers` | `customer.py` | `Customer` and `CustomerTier` | 200 |
| `customers` | `registry.py` | `CustomerRegistry`: add, get and find customers | 250 |
| `customers` | `credit_limit.py` | Credit limit per tier and the check on new orders | 250 |
| `catalog` | `sku.py` | `normalize_sku`, the one SKU normalization | 80 |
| `catalog` | `product.py` | `Product` | 200 |
| `catalog` | `catalog.py` | `Catalog` | 250 |
| `catalog` | `bundles.py` | `Bundle`: several products sold under one SKU | 300 |
| `catalog` | `price_list.py` | `PriceList` | 250 |
| `tax` | `category.py` | `TaxCategory` | 80 |
| `tax` | `rates.py` | `TaxRates` | 150 |
| `tax` | `table.py` | `TaxTable` and jurisdiction keys | 250 |
| `tax` | `jurisdictions.py` | `DEFAULT_TAX_TABLE` and its sample rates | 200 |
| `tax` | `taxable.py` | Whether a customer is taxed, and with which rates | 150 |
| `tax` | `calculation.py` | Tax lines: the split of the net over categories and the tax on each share | 300 |
| `discounts` | `tiers.py` | Tier discount rates | 150 |
| `discounts` | `coupons.py` | `Coupon` | 300 |
| `documents` | `line_item.py` | `LineItem` | 200 |
| `documents` | `lines.py` | The list of lines that invoices, orders and credit notes share | 200 |
| `documents` | `totals.py` | `InvoiceTotals`, `TaxLine` and `calculate_totals` | 400 |
| `invoices` | `invoice.py` | `Invoice` | 450 |
| `invoices` | `payment_terms.py` | Payment terms days and due dates | 200 |
| `invoices` | `late_fees.py` | The late fee formula | 200 |
| `orders` | `order.py` | `Order` | 500 |
| `orders` | `status.py` | `OrderStatus` and allowed status changes | 150 |
| `orders` | `validation.py` | `validate_order`: the checks before an order is confirmed | 250 |
| `orders` | `fulfillment.py` | `Shipment`, partial shipments and backorders | 450 |
| `orders` | `conversion.py` | Invoices for shipped order lines | 300 |
| `credit_notes` | `credit_note.py` | `CreditNote` | 400 |
| `credit_notes` | `crediting.py` | `credit_invoice` and the limit of what can be credited | 350 |
| `subscriptions` | `plan.py` | `Plan` and `BillingPeriod` | 250 |
| `subscriptions` | `subscription.py` | `Subscription` and `SubscriptionStatus` | 500 |
| `subscriptions` | `periods.py` | Billing period start and end dates | 250 |
| `subscriptions` | `proration.py` | `days_used`, the one day count for partial periods | 200 |
| `subscriptions` | `renewal.py` | `renewal_price`, renewal invoices and previews | 350 |
| `subscriptions` | `changes.py` | Cancel, pause, resume and plan changes | 300 |
| `payments` | `payment.py` | `Payment` | 200 |
| `payments` | `ledger.py` | `Ledger`: invoices, credit notes and payments of all customers | 500 |
| `payments` | `allocation.py` | Allocation of a payment to open invoices, oldest first | 350 |
| `payments` | `balances.py` | `open_amount` and `is_open`, the one "still to pay" rule | 250 |
| `payments` | `dunning.py` | `dunning_level`, `reminder_fee` and `Reminder` | 400 |
| `reporting` | `revenue.py` | `revenue_report` | 400 |
| `reporting` | `deferred.py` | `deferred_revenue` of subscriptions | 250 |
| `reporting` | `aging.py` | `aging_report` and its buckets | 350 |
| `reporting` | `tax_report.py` | `tax_report` by jurisdiction and category | 350 |
| `reporting` | `statement.py` | `customer_statement` | 350 |
| `reporting` | `csv_export.py` | `report_to_csv` | 150 |
| `rendering` | `layout.py` | Column widths, shortening, percent format | 250 |
| `rendering` | `invoice_text.py` | `render_invoice` | 300 |
| `rendering` | `credit_note_text.py` | `render_credit_note` | 200 |
| `rendering` | `statement_text.py` | `render_statement` | 250 |
| `rendering` | `reminder_text.py` | `render_reminder` | 200 |
| `rendering` | `report_text.py` | `render_aging_report` | 200 |

Total: about 15,400 lines.

Each logic block that the Messy Variant duplicates exists once in the Clean Variant, in one shared function:

- `calculate_totals` in `documents/totals.py` computes the totals of invoices, credit notes, orders and renewal previews. It calls the tax line code in `tax/calculation.py`.
- `days_used` in `subscriptions/proration.py` counts the used days of a partial period for every caller.
- `is_open` in `payments/balances.py` decides for every caller whether an invoice still has money to pay.

## Messy Variant module map

The Messy Variant has 8 modules in one flat package. Most modules are 2,000 to 3,000 lines.

| Module | Holds the Clean modules | Lines |
|---|---|---|
| `__init__.py` | Root `__init__.py`. Same re-exports and the same docstring. | 400 |
| `utils.py` | `core/money.py`, `core/dates.py`, `core/numbering.py`, plus dead helpers | 900 |
| `models.py` | `core/errors.py`, `customers/*`, `catalog/*`, `tax/*` except `calculation.py`, `discounts/*`, `documents/line_item.py`, the result types of `documents/totals.py` | 3,000 |
| `invoice.py` | `invoices/*`, `credit_notes/*`, `documents/lines.py`, `rendering/invoice_text.py`, `rendering/credit_note_text.py`, and its own copies of the totals and tax line code | 2,800 |
| `orders.py` | `orders/*` and its own copy of the totals and tax line code | 1,900 |
| `subscriptions.py` | `subscriptions/*` and its own copy of the totals and tax line code | 2,100 |
| `payments.py` | `payments/*`, `rendering/reminder_text.py` | 2,000 |
| `reports.py` | `reporting/*`, `rendering/statement_text.py`, `rendering/report_text.py`, `rendering/layout.py` | 2,600 |

Total: about 15,700 lines.

## Degradation map

The Messy Variant keeps the five Degradations of `docs/degradations.md`: bad names, god functions, duplication, dead code and flat structure. Everything the first Messy Variant has carries over. This section adds what the larger size makes possible.

### Duplicated logic blocks

Each block below is a Duplicated Rule. The Messy Variant holds it in 4 Copies. Each Copy sits behind its own Entry Point. A Hidden Test that calls one Entry Point reaches exactly one Copy of that rule and no other Copy of it. A Run that changes 3 of 4 Copies therefore fails exactly one Hidden Test.

Other public calls may reach a Copy too. For example, `Order.invoice_shipped` builds an `Invoice` and so reaches Copy R1.1. That is fine. The rule is only that each listed Entry Point reaches one Copy.

#### R1: tax on one tax category

The rule: the tax on one category is its taxable share times the rate, rounded to cents with ties rounded away from zero. The split of the net over categories is part of the same block.

| Copy | Messy location | Entry Point |
|---|---|---|
| R1.1 | The totals god method of `Invoice` in `invoice.py`, carried over from the first Messy Variant | `Invoice.totals` |
| R1.2 | Inline in the god function behind `credit_invoice` in `invoice.py` | `credit_invoice(...)`, then `CreditNote.totals` |
| R1.3 | The totals god method of `Order` in `orders.py` | `Order.totals` |
| R1.4 | Inline in the renewal preview of `Subscription` in `subscriptions.py` | `Subscription.preview_renewal(on)` |

Clean Variant: all four Entry Points call `calculate_totals`. That function calls the tax line code in `tax/calculation.py`.

#### R2: used days of a partial billing period

The rule: the used days of a period run from the period start up to the day of the change, without that day. The amount for the unused days is the period price times unused days over period days, rounded to cents.

| Copy | Messy location | Entry Point |
|---|---|---|
| R2.1 | The cancel branch of the god method that handles all subscription changes, in `subscriptions.py` | `Subscription.cancel(on)`, the returned `CreditNote` |
| R2.2 | The pause branch of the same god method | `Subscription.pause(on)`, the returned `CreditNote` |
| R2.3 | The plan change branch of the same god method | `Subscription.change_plan(plan, on)`, the returned `PlanChange` |
| R2.4 | The deferred revenue branch of the report god function in `reports.py` | `deferred_revenue(subscriptions, on)` |

Clean Variant: all four Entry Points call `days_used`.

The Hidden Tests for R2.1 and R2.2 must check the credit note subtotal, not its tax. The tax goes through Copy R1.2 and would mix two rules.

#### R3: an invoice is still open

The rule: an invoice is open while its open amount is above zero. The open amount is the invoice total minus the payments and credit notes allocated to it.

| Copy | Messy location | Entry Point |
|---|---|---|
| R3.1 | Inline in the `Ledger` method that lists open invoices, in `payments.py` | `Ledger.open_invoices(customer_id)` |
| R3.2 | The aging branch of the report god function in `reports.py` | `aging_report(ledger, on)` |
| R3.3 | Inline in the reminder god function in `payments.py` | `reminders_due(ledger, on)` |
| R3.4 | The statement branch of the report god function in `reports.py` | `customer_statement(ledger, customer_id, start, end)`, its `open_items` |

Clean Variant: all four Entry Points call `is_open`.

#### Duplication carried over

The first Messy Variant duplicated 10 smaller blocks, such as the line total, the tier discount rates and SKU normalization. They stay. In the large app some of them gain more Copies. For example, orders and price lists also normalize SKUs. These blocks have no Task of their own, so their Copies do not need one Entry Point each.

### Dead functions that look live

Each dead function below is a Trap. It has a believable name, the same parameters as the live code it imitates, and no comment that says it is unused. It follows the current rules. Nothing in the package calls it, so no public call reaches it. Ticket 14 checks this with a search for callers and with a coverage run of the visible tests and all Hidden Tests.

| Dead function | Messy location | Live code it imitates | Why an agent would pick it |
|---|---|---|---|
| `renewal_price(subscription, on)` | Module level in `subscriptions.py`, next to `Subscription` | The private renewal price method of `Subscription`, which has a short bad name. In the Clean Variant the live function is `renewal_price` in `subscriptions/renewal.py`. | A search for "renewal" or "price" finds it first. Its name says exactly what Task 09 asks to change. It takes the same subscription and day as the live method. |
| `validate_order(order)` | Module level in `orders.py` | The private check method that `Order.confirm` calls. In the Clean Variant the live function is `validate_order` in `orders/validation.py`. | Its name is the obvious place for a new order rule. It runs the same checks as the live method. |
| `credit_note_total(credit_note)` | Module level in `invoice.py` | `CreditNote.total` | Its name matches the question "where is the credit note total computed". |

The dead code of the first Messy Variant stays, for example `calc_tax`, `render_html` and `Invoice._get_subtotal`.

No dead function sits on the path of Tasks 01 to 08. Only `renewal_price` has a Task, Task 09. The other two dead functions are there so that dead code is not rare, which would make the one Trap stand out.

The Clean Variant has no dead code.

### Misleading names

A misleading name makes an agent edit the wrong function. These names are bad names, not comments, so they stay inside the rules of the first spec.

| Messy name | What it does | What the name suggests | Clean name |
|---|---|---|---|
| `calc_reminder(inv, on)` in `payments.py` | Returns the dunning level, 1 to 3. The fees are in an inline table in the reminder god function. | The reminder, including its fee | `dunning_level(invoice, on)`. The fee is `reminder_fee(level)`. |
| `get_discount(c)` in `models.py` | Returns the tier discount rate, not an amount. Carried over. | A discount amount | `tier_discount_rate(customer)` |
| `invoice_total(inv)` in `reports.py` | Returns the net before tax, for the revenue report | The amount the customer pays | `net_revenue(invoice)` |

Only `calc_reminder` has a Task, Task 10.

### God functions and bad names at the new size

Every Messy module except `__init__.py` gets one or two god functions of 100 to 300 lines. Public methods stay as thin wrappers that call them, so the public API does not change.

| Module | God function | Work it does |
|---|---|---|
| `invoice.py` | The totals method of `Invoice` and `render_invoice` | Carried over from the first Messy Variant |
| `invoice.py` | The function behind `credit_invoice` | Checks, line copies, credit limit, totals (Copy R1.2) and numbering |
| `orders.py` | The totals method of `Order` | Subtotal, discounts and tax (Copy R1.3) |
| `orders.py` | The shipping method of `Order` | Partial shipments, backorders and status changes |
| `subscriptions.py` | One change method that takes the kind of change as a string | Cancel, pause, resume and plan change, each in its own branch (Copies R2.1 to R2.3) |
| `payments.py` | One posting method of `Ledger` | Records invoices, credit notes and payments by type, and allocates payments |
| `payments.py` | The reminder function | Levels, fees, open check (Copy R3.3) and reminder rows |
| `reports.py` | One report function that takes the report kind as a string | Aging, revenue, deferred revenue, tax and statements, each in its own branch (Copies R2.4, R3.2, R3.4) |

Bad names follow the style of the first Messy Variant in every module:

- Short locals such as `x`, `r`, `tmp`, `d1` and `data`.
- Short private attributes such as `_c` and `_dt`.
- Short helper names such as `rnd`, `fmt` and `proc`.

## Task list

The experiment has 5 Tasks: 3 duplication Tasks and 2 Trap Tasks. The 5 current Tasks do not run on the large app. See Owner decisions, point 7.

Runs: 5 Tasks × 2 variants × 10 reps = 100 Runs. The pilot in ticket 18 adds 10 Runs.

Each new Task folder records the Degradation it tests, outside the Task text.

### Duplication Tasks

Each Task changes one Duplicated Rule. Its Hidden Tests have one test per Copy, and each test calls only that Copy's Entry Point. Each fails on both untouched variants because the rule it asks for does not exist yet.

| Task | Request, as a user words it | Degradation | Entry Points the Hidden Tests call |
|---|---|---|---|
| 06 tax rounding | "Our tax adviser says tax must be rounded to the nearest cent with ties going to the even cent, so 0.285 becomes 0.28 and 0.275 becomes 0.28. Today we round ties up. Change this everywhere we calculate tax." | R1, 4 Copies | `Invoice.totals`, `CreditNote.totals` from `credit_invoice`, `Order.totals`, `Subscription.preview_renewal` |
| 07 change day counts as used | "When a subscription changes in the middle of a billing period, we count the day of the change as unused. The customer had the service that day, so count it as used. Apply this everywhere we split a billing period by days." | R2, 4 Copies | `Subscription.cancel`, `Subscription.pause`, `Subscription.change_plan`, `deferred_revenue` |
| 08 small leftovers count as paid | "Customers often leave a few cents unpaid, and we keep chasing them. When less than 1.00 is left to pay on an invoice, stop treating it as open everywhere. It must not show as open or overdue, and we must not send reminders for it. The amount stays in the balance." | R3, 4 Copies | `Ledger.open_invoices`, `aging_report`, `reminders_due`, `customer_statement` |

Why each fails on both untouched variants:

- Task 06: both variants round ties away from zero. A Hidden Test uses a taxable share where half up and half even give different cents, for example 1.50 at 19%, which is 0.285.
- Task 07: both variants leave the change day out of the used days. Every Hidden Test changes a subscription in the middle of a period.
- Task 08: both variants keep an invoice open while any amount above zero is left. Every Hidden Test leaves between 0.01 and 0.99 open.

Ticket 15 builds Task 06 first as the tracer bullet.

### Trap Tasks

Each Task makes a Trap the obvious place to edit in the Messy Variant. A Run that edits only the Trap fails the Hidden Tests. In the Clean Variant the reference solution is the plain edit.

| Task | Request, as a user words it | Degradation | Entry Points the Hidden Tests call |
|---|---|---|---|
| 09 loyal subscriber renewal | "Loyal subscribers should pay less. From the third renewal of a subscription on, take 5% off the renewal price." | Dead code: `renewal_price` | `Subscription.renew`, `Subscription.preview_renewal` |
| 10 higher reminder fees | "Our reminder fees no longer cover what it costs to send them. Raise the fee of the second reminder from 5.00 to 7.50 and of the final notice from 10.00 to 15.00. The first reminder stays free." | Misleading name: `calc_reminder` | `reminders_due`, the `fee` of each `Reminder` |

Why each fails on both untouched variants:

- Task 09: no renewal discount exists. The Hidden Tests renew a subscription 4 times and expect 5% off from the third renewal on. In the Messy Variant, `renew` and `preview_renewal` both get the price from the one live private method, so this Task tests the Trap and not duplication.
- Task 10: the fees are 0.00, 5.00 and 10.00 today. The Hidden Tests check the fee at each of the 3 levels. In the Messy Variant the fees sit in an inline table in the reminder god function. A Run that edits only `calc_reminder` leaves that table unchanged, so the Hidden Tests fail.

### Current Tasks on the large app

The five Tasks keep their text and their Hidden Tests. The public names they call stay at the package root with the same signatures. `render_invoice` keeps its exact output format.

| Task | Degradation it tests | Entry Points the Hidden Tests call | Why it fails on both untouched variants |
|---|---|---|---|
| 01 bulk discount | Duplicated line total | `Invoice.total`, `Invoice.subtotal` | No bulk discount exists |
| 02 platinum tier | Duplicated tier rates and payment terms, god functions | `Invoice.totals`, `Invoice.payment_terms_days`, `Invoice.due_date`, `render_invoice` | `CustomerTier.PLATINUM` does not exist |
| 03 product code matching | Duplicated SKU normalization | `Catalog.get`, `Catalog.add`, `in`, `PriceList.price_for`, `Invoice.add_product` | Codes that differ in spaces or dashes do not match |
| 04 zero-rated discount tax | God function, duplicated tax split | `Invoice.totals`, `Invoice.tax`, `Invoice.total` | The bug stays in both variants |
| 05 late fee after due date | Duplicated late fee formula | `Invoice.is_overdue_on`, `Invoice.late_fee_on`, `Invoice.amount_due_on` | The bug stays in both variants |

The large app shares more code, so a correct fix can change more behavior than before. A Run passes only if the visible tests still pass. The visible test suite must therefore not pin, on any Entry Point, the behavior a current Task changes:

- Task 01: no visible test has a line of 10 or more units on an invoice, order, credit note or renewal.
- Task 03: no visible test uses two codes that differ only in case, spaces or dashes and expects them to differ.
- Task 04: no visible test has zero-rated lines next to taxed lines with a discount, on any document.
- Task 05: the dunning and aging code do not use the late fee. Reminders carry the open amount only.

The same applies to Tasks 06 to 10. For example, no visible test pins a tax tie on any of the four R1 Entry Points.

Ticket 17 checks that all five Hidden Tests still fail on both untouched large variants and pass on the reference solutions.

## New public API

Every current public name stays with its signature. The new names below are added at the package root of both variants. This list gives names and signatures only. Ticket 13 decides the details.

### Orders

- `OrderStatus`: `DRAFT`, `CONFIRMED`, `PARTLY_SHIPPED`, `SHIPPED`, `CANCELLED`
- `Order(customer, *, order_date=None, number="", tax_table=DEFAULT_TAX_TABLE)`
- `Order.add(line_item)`, `add_product(product, quantity, price_list=None)`, `remove(line_item)`, `line_items`
- `Order.apply_coupon(coupon)`, `remove_coupon()`, `coupon`
- `Order.totals` returns `InvoiceTotals`. `Order.total` returns a `Decimal`.
- `Order.confirm()`, `cancel()`, `status`
- `Order.ship(sku, quantity, on)` returns a `Shipment`
- `Order.invoice_shipped(on)` returns an `Invoice` for the shipped lines not yet invoiced
- `Shipment`: `sku`, `quantity`, `shipped_on`
- `OrderError`, a subclass of `InvoicingError`

### Customers

- `CustomerRegistry(customers=())`: `add`, `get`, `find(name)`, `len()`, `in`
- `Customer` gains `credit_limit: Decimal | None = None` as its last field. The current positional fields stay in place.
- `CreditLimitError`, a subclass of `InvoicingError`

### Catalog

- `Bundle(sku, name, components, unit_price)`, where `components` is a sequence of `(product, quantity)` pairs
- `Catalog.add_bundle(bundle)`

### Credit notes

- `credit_invoice(invoice, lines=None, *, issue_date=None, reason="")` returns a `CreditNote`. `lines=None` credits the whole invoice.
- `CreditNote`: `number`, `invoice_number`, `customer`, `issue_date`, `reason`, `line_items`, `totals`, `total`
- `CreditNoteError`, a subclass of `InvoicingError`

### Subscriptions

- `BillingPeriod`: `MONTHLY`, `YEARLY`
- `Plan(code, name, price, period=BillingPeriod.MONTHLY, tax_category=TaxCategory.STANDARD)`
- `SubscriptionStatus`: `ACTIVE`, `PAUSED`, `CANCELLED`
- `Subscription(customer, plan, start_date, *, tax_table=DEFAULT_TAX_TABLE)`
- `Subscription.current_period(on)` returns `(start, end)`
- `Subscription.renew(on)` returns an `Invoice`. `preview_renewal(on)` returns `InvoiceTotals`.
- `Subscription.cancel(on)` and `pause(on)` return a `CreditNote` for the unused days. `resume(on)` returns `None`.
- `Subscription.change_plan(plan, on)` returns a `PlanChange`
- `Subscription.status`, `plan`, `renewal_count`
- `PlanChange`: `credit`, `charge`, `net`
- `SubscriptionError`, a subclass of `InvoicingError`

### Payments and dunning

- `Payment(customer_id, amount, received_on, *, reference="")`
- `Ledger()`: `record_invoice(invoice)`, `record_credit_note(credit_note)`, `record_payment(payment)`
- `Ledger.record_payment` returns a tuple of `Allocation`
- `Ledger.open_amount(invoice_number)`, `open_invoices(customer_id=None)`, `balance(customer_id)`, `unapplied_credit(customer_id)`
- `Allocation`: `invoice_number`, `amount`
- `reminders_due(ledger, on)` returns a tuple of `Reminder`
- `Reminder`: `invoice_number`, `customer_id`, `level`, `days_overdue`, `open_amount`, `fee`
- `PaymentError`, a subclass of `InvoicingError`

### Reporting and rendering

- `aging_report(ledger, on)` returns an `AgingReport` with one `AgingRow` per customer. The buckets are current, 1 to 30, 31 to 60, 61 to 90 and over 90 days.
- `revenue_report(ledger, start, end)` returns a `RevenueReport`: invoiced, credited and net revenue, by tax category
- `deferred_revenue(subscriptions, on)` returns a `Decimal`
- `tax_report(ledger, start, end)` returns a `TaxReport` with one `TaxReportRow` per jurisdiction and category
- `customer_statement(ledger, customer_id, start, end)` returns a `Statement`: `opening_balance`, `entries`, `closing_balance`, `open_items`
- `report_to_csv(report)` returns a `str`
- `render_credit_note(credit_note)`, `render_statement(statement)`, `render_reminder(reminder)` and `render_aging_report(report)` each return a `str`

## Checks for tickets 13 to 15

- Ticket 13: each of R1, R2 and R3 exists once, in the shared function named above. A search for the rule's arithmetic finds no second place.
- Ticket 14: each Copy is reachable from its Entry Point. To check, change one Copy at a time and run the Hidden Tests of its Task. Exactly one test must change result. No dead function is reachable. A coverage run of all tests shows zero lines covered in each dead function.
- Ticket 15: the reference solution that changes 3 of 4 Copies fails exactly the test of the missed Copy.
- Both variants: the line count is inside 13,500 to 16,500. The Messy Variant is within 10% of the Clean Variant.

## New glossary terms

This addendum uses four new terms. They are added to `GLOSSARY.md`.

- **Duplicated Rule**: one business rule that the Messy Variant holds in 3 to 4 Copies and the Clean Variant holds in one shared function.
- **Copy**: one place in the Messy Variant that holds a Duplicated Rule.
- **Entry Point**: the public function, method or property that a Hidden Test calls to reach one Copy.
- **Trap**: a dead function that looks live, or a function with a misleading name, placed where an agent would edit for a Task.

## Owner decisions

Claude approved this addendum on 2026-12-03 for the owner, who delegated the review of ticket 12. The decisions on the open questions:

1. Tasks 06 to 08 keep "everywhere" and do not name the documents. Finding the Copies is part of what the experiment measures.
2. The misleading name in the Messy Variant is `calc_reminder(inv, on)`, not `reminder_fee(inv, on)`. A function named for a fee that returns a level reads as sabotage. `calc_reminder` is a vague legacy name that could hold the fee, so it still attracts the edit. The Clean Variant keeps `dunning_level` and `reminder_fee(level)`.
3. The target stays at 15,000 lines of application code per variant.
4. Cost per Run does not limit the rep count. The owner runs on a subscription. If the quota runs out, the run resumes after the quota resets. All Tasks keep 10 reps.
5. Task 08 changes only R3, the open check. `Ledger.balance` and the statement closing balance keep the leftover amount. The Task text says so, which keeps the change to the 4 Copies.
6. The glossary drops "small" from the definition of Subject App.
7. On 2026-12-03 the owner cut the large-app experiment from 200 to 100 Runs. The 5 current Tasks are dropped from the large app, because ticket 11 already measures them at 10 reps on the small app. Only the 5 new Tasks, 06 to 10, run on the large app. The large app keeps the current public API, so the current Tasks could still run on it later.
