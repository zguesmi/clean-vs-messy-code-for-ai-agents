# 13: Large Clean Variant

**What to build:** The Clean Variant grown to the size and module map in the ticket 12 addendum. The current public API stays, so the current Tasks and Hidden Tests still apply. A visible test suite covers the new areas through the public API only.

**Blocked by:** 12

**Status:** resolved

- [x] Line count is inside the target range from ticket 12
- [x] Module map matches ticket 12
- [x] Every logic block that ticket 12 marks for duplication exists once, in one shared function called by every entry point
- [x] The visible test suite passes and calls only the public API
- [x] The current five Hidden Tests still fail on the untouched variant

## Comments

Stopped on 2026-12-03 before the quota ran out. All work so far is committed, in 4 commits from a1f2735 to 1e02e4a.

- Done: the core, customers, catalog, tax, discounts, documents, invoices, credit notes, orders, subscriptions and payments packages. Each has visible tests.
- Not done: the reporting package, and the rest of the rendering package. The rendering package has `layout`, `invoice_text` and `credit_note_text`.
- Size: 2,880 lines of application code against a target of 13,500 to 16,500, and 3,402 lines of visible tests against about 8,000. The finished packages came out well below their line budgets in `spec.md`. To meet the target, add depth with real business rules. Do not pad.
- Not checked yet: R1, R2 and R3 each in one place, the full visible suite, the five current Hidden Tests failing on the untouched variant, and the code review.
- Next step: run a Sonnet subagent with the same instructions to finish the remaining packages, then deepen every package to the line target.

2026-12-04, final comment.

Result: all five checklist items pass. Status is resolved.

Counts, taken with `find variants/large-clean-codebase/invoicing -name '*.py' | xargs cat | wc -l`, which counts blank lines and docstrings:

- Application code: 13,522 lines. The target is 13,500 to 16,500. The margin above the floor is small.
- Visible tests: 13,142 lines, 1,587 tests. The target was about 8,000. The tests are 64% above it, because every added feature got tests.

Checklist:

- Line count: inside the range, see above.
- Module map: the 57 modules and the root `__init__.py` match the map in `spec.md`. No module was added or renamed.
- R1, R2 and R3: R1 (tax per category) is computed once, in `tax/calculation.py`. R2 (used days) is in `subscriptions/proration.py` `days_used`, and `unused_days` and `unused_amount` build on it. R3 is `is_open` in `payments/balances.py`. Every other open check calls it, including allocation, direct debit and the debtor report. I searched for the arithmetic and found no second place.
- Visible suite: 1,587 tests pass. They import only names from the package root.
- Hidden Tests: I copied the variant to a temp folder with each `tasks/small/NN/hidden_tests` folder, as `harness/run.py` does. All five fail on the untouched variant: Task 01 (3 failed), 02 (4), 03 (10), 04 (3) and 05 (8).

Code review: I ran the code-review skill on the changes since 9512f0c. I fixed these findings:

- Visible tests pinned behaviour that Tasks 06, 09 and 10 change: two tax ties, renewal prices from the third renewal on, and the fee values 5.00 and 10.00. The tests now avoid ties, stop at two renewals and compare fees to the fees the code returns. Task 01 pins: lines of 10 or more units are gone from the tests, except one test that needs 10,000 units to reach the 9,999 line limit and checks only the error.
- Dead code removed: `Fulfillment.is_late`, `days_to_complete`, `CreditNote.is_empty_value`, `is_taxed` and `renewal_line`.
- One percent formatter (`format_percent` in `core/money.py`) replaces five copies.
- Not fixed, on purpose: about 80 public methods that tests call but the library does not call itself. They are part of the public API.

Decisions:

1. The new root API is larger than the spec list, about 350 names. It is the public API for ticket 14. The Messy Variant must match every name and behaviour that visible tests use. Tickets 14 should copy `variants/large-clean-codebase/tests` and the root `__all__`.
2. Additions beyond the spec list: ledger features (refunds, write-offs, disputes, payment plans, period close, audit trail), subscription features (trial, seats, add-ons, coupons, term, scheduled changes, suspension), reports (period, customer, SKU, cash, tax return, forecast, dashboard) and renderers (Markdown, HTML, emails). Optional parameters were added to existing calls, for example `Subscription.pause(on, resume_on=None)` and `Order.confirm(*, outstanding, on)`. Current positional fields stay in place.
3. `deferred_revenue` counts every active subscription from its start date, billed in advance, without needing a renewal invoice.
4. `Customer`, `Product`, `LineItem` and `Coupon` gained optional trailing fields. The visible API test checks that the current parameters keep their place.
5. The default tax table has a home country (DE). Reverse charge only applies to a customer with a VAT ID, so the current Tasks are not affected.
6. `LineList.add_product` now checks `price_list is not None`. A price list with only quantity breaks has no prices of its own, so it counted as empty before.
7. The visible tests do not pin the fee table in `payments/dunning.py`, so Task 10 can change it. They also avoid a third renewal price check for Task 09.
8. Closing a month in `close_month` records reminders as sent, so the dunning job must not run twice a day for the same level.
9. Line counts of visible tests are well above the target. Ticket 14 does not need to match test size, only behaviour.
