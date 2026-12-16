# 04: Remaining four Tasks

**What to build:** Add Tasks 2–5 (two features and two bug fixes) so there are five Tasks in total. Each targets logic the Degradations make harder to locate or change (e.g. a rule duplicated in the Messy Variant, or logic buried in a god function). For the bug-fix Tasks, plant the bug identically in both variants so the visible tests do not catch it. Each Task is a plain-language request with no hints, plus Hidden Tests (public API only) and a reference solution for each variant.

**Blocked by:** 03

**Status:** resolved

- [x] Five Tasks total: three features, two bug fixes
- [x] Each Task's wording has no file, function, or location hints
- [x] Planted bugs behave identically in both variants; visible tests still pass on both
- [x] For every Task: Hidden Tests fail on both untouched variants
- [x] For every Task: Hidden Tests and visible tests pass with the reference solution applied to each variant
- [x] Fake-agent harness smoke test passes/fails as expected for all 5 Tasks × 2 variants

## Comments

Tasks 2 to 5 are in `tasks/small/`, with the same layout as Task 1:

- `02-platinum-tier`, feature. Adds a tier with 15% off and 90 days to pay. In the Messy Variant the tier rates are in `get_discount` and again in `Invoice._calc`, and the payment terms are in `Invoice.payment_terms_days` and again in `Invoice.due_date`.
- `03-product-code-matching`, feature. SKU lookups ignore case, spaces and dashes. In the Messy Variant SKU normalization is written out in four places in `models.py`.
- `04-zero-rated-discount-tax`, bug fix. In the Messy Variant the split of the discounts over tax categories is inside the god function `Invoice._calc`.
- `05-late-fee-after-due-date`, bug fix. In the Messy Variant the late fee formula is in `Invoice.late_fee_on` and again in `Invoice.amount_due_on`.

Planted bugs, the same in both variants:

- Task 4: zero-rated lines take no share of the discounts. The taxed categories take the whole discount, so the tax is too low and can go negative. Clean Variant: `_taxable_amounts` in `totals.py`. Messy Variant: `Invoice._calc` in `invoice.py`.
- Task 5: the late fee counts days from the end of the standard 30-day terms, not from the invoice's due date. Silver and Gold customers pay a fee before their due date. Clean Variant: `Invoice.late_fee_on` passes the due date of a customer with no tier. Messy Variant: `Invoice.late_fee_on` and `Invoice.amount_due_on`.

The comments next to the Task 4 code describe what the code does, in both variants, so no comment is misleading. No comment or docstring in either variant points at a planted bug. The visible tests still pass on both variants. A one-off script, not kept in the repo, ran 3,000 random invoices through both variants after the bugs were planted and got the same 85,935 results. Before the bugs, the results were different, so the script reaches the planted code.

The Task 1 reference for the Messy Variant is a whole copy of `invoice.py`, so it now carries both planted bugs. `tasks/tests/test_tasks.py` checks every Task on every variant with the fake agents: the Hidden Tests fail on the untouched variant, and the Hidden Tests and visible tests pass with the reference. It replaces the two Task 1 smoke tests in `runner/tests/test_run.py`. The harness has `all_tasks` and `all_variants` for the default Task and variant lists.

Decisions by the experimenter on 2026-11-30:

- The Task 4 comments stay as they are. They describe what the code does in both variants. The Clean Variant's comments are more detailed, and that is part of what "clean" means.
- The Task 2 Hidden Test keeps the strict check on the exact printed line `Platinum tier discount (15%)          -15.00`. The new tier must render like the existing tiers.
