# 14: Large Messy Variant

**What to build:** The Messy Variant derived from the large Clean Variant. It has the five Degradations from `docs/degradations.md`, the 3 to 4 copies of each logic block from the ticket 12 Degradation map, and the dead functions that look live. The public API and the visible test suite are the same as in the Clean Variant.

**Blocked by:** 13

**Status:** resolved

- [x] The visible test suite is a byte-identical copy and passes, which proves Behavioral Equivalence
- [x] Each duplicated copy is reachable through the public entry point that ticket 12 names
- [x] No dead function is reachable from the public API
- [x] No misleading comments, as in the first Messy Variant
- [x] `docs/degradations.md` lists every copy and every dead function by name
- [x] A human reviews the Clean-to-Messy diff (Claude reviewed it for the owner, see the comment of 2026-12-10)

## Comments

2026-12-04. Built `variants/large-messy-codebase/`. All checklist items pass except the human review of the Clean-to-Messy diff, which stays open for the owner.

Counts, from `find variants/large-messy-codebase/invoicing -name '*.py' | xargs cat | wc -l`: Messy 13,544 lines, Clean 13,512 lines (Clean lost two unused helpers, see decision 7). Messy is 0.2% above Clean. The margin above the 13,500 floor is 44 lines, so a later edit that removes code must add some back. 1,587 visible tests pass. `diff -r` of the two `tests` folders is empty. The root docstring and `__all__` are identical, and a script compared the signature, fields and public members of all 355 exported names (only module paths differ).

Clean-to-Messy diff: commits 611b54c^..HEAD, paths `variants/large-messy-codebase` and `docs/degradations.md`. Or `diff -r variants/large-clean-codebase/invoicing variants/large-messy-codebase/invoicing`.

Copies (details and locations in `docs/degradations.md`):

- R1: `_calc_inv` (behind `Invoice.totals`), `_credit_inv` (behind `credit_invoice`), `Order.totals`, `preview_renewal`.
- R2: the cancel, pause and plan branches of `Subscription._chg`, and the deferred branch of `_rep` in `reports.py`.
- R3: `Ledger.open_invoices`, the aging branch of `_rep`, `reminders_due`, and the statement branch of `_rep`.

Dead functions: `renewal_price`, `validate_order`, `credit_note_total`, `to_cents`, `from_cents`, `check_positive`, `calc_tax`, `TaxTable._add`, `render_html`, `Invoice._get_subtotal`.

How reachability was checked. The scripts are in `.scratch/scale-up-experiment/checks/`, outside the variant. `probe.py` calls the 12 entry points through the public API. `mutate.py` copies Messy to a temp folder, changes one Copy (tax tie rounding to half even, the used days plus one, or the open threshold from 0 to 1.00) and runs the probe. For each of the 12 Copies, exactly its own entry point changed and the other 11 did not. `fuzz.py` ran 1,500 random invoices, orders, subscriptions and a random ledger through Clean and Messy. All 5,747 results were equal. Dead code: a coverage run of the visible tests shows zero covered lines in each dead function, `deadscan.py` and a grep find no caller. The five current Hidden Tests fail on the untouched Messy Variant like on Clean: Task 01 (3 failed), 02 (4), 03 (10), 04 (3), 05 (8). New Hidden Tests for Tasks 06 to 10 do not exist yet, so coverage with them was not run.

Decisions:

1. Flat modules: 7 plus `__init__.py`, as in the spec. The layout helpers (`rendering/layout.py`) sit in `models.py` and not in `reports.py`, because the invoice text needs them and `invoice.py` cannot import `reports.py`.
2. A Copy is inline code. No `calculate_totals`, `days_used`, `unused_amount` or `is_open` exists in Messy. The R1 tax rounding is written out in each Copy as `.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)`, not through `rnd`. A change to `rnd` would otherwise fix all Copies at once.
3. R1.1 is a module function `_calc_inv`, not a method body, because `calculate_totals_from_gross`, `Order.shipping_quote` and a `CreditNote` made without `credit_invoice` need the same code. The `totals` property of `Invoice` calls it. `credit_invoice` stores the totals of its Copy R1.2 in the note.
4. The other callers of a rule have their own inline code, so no non-entry call reaches a Copy. The list is in `docs/degradations.md`.
5. God functions are shorter than the 100 to 300 lines in the spec. The Clean logic they merge is small. I did not pad them. Sizes: `_calc_inv` 62, `_credit_inv` 117, `render_invoice` 57, `Order.totals` 67, `Order._shp` 36, `Subscription._chg` 59, `Ledger._post` 59, `_rep` 60, `reminders_due` 18. The Messy modules are also smaller than the spec map, because the Clean Variant is 13,512 lines and not 15,400.
6. The live Trap code: `Subscription._rp` (the live renewal price), `Order._val` (the live order check), `calc_reminder(inv, on)` (the dunning level; `reminders_due` holds its own fee table, `REMINDER_FEES` stays for the other fee callers), `get_discount(c)` and `invoice_total(inv)`.
7. Clean fix: `rendering/layout.py` had two unused functions, `rule` and `centered`. They were dead code in the Clean Variant. I removed them from Clean and did not add them to Messy. Clean is now 13,512 lines. Visible tests are unchanged.
8. Seven public docstrings differ from Clean because they named a function or a shared place that Messy does not have. They are listed in `docs/degradations.md`.

For ticket 15:

- The R1.2 Hidden Test must credit part of the invoice. If it credits the whole invoice and a Run changes only R1.1, the credit total is above the invoice total and `credit_invoice` raises `CreditNoteError`. That fails the R1.2 test too, so one missed Copy would fail two tests.
- The R2.1 and R2.2 tests must check the credit note subtotal, as the spec says.
- `mutate.py` anchors on exact text of the Messy files. Update the anchors if a Copy changes.
- Task 10: `REMINDER_FEES` and `reminder_fee` still exist for the other callers. A Run that edits only those fails the `reminders_due` test.
- Task 09: the live price is `Subscription._rp`. The module function `renewal_price` is dead.
- Not checked: Hidden Tests for Tasks 06 to 10 against the Copies, because they do not exist.

Code review: ran the code-review skill on the changes since 1b98f11. Fixed: committed `.coverage` files (removed and ignored), and the facts in `docs/degradations.md` (docstring list, missing size, wording of the dead-code claim, terms). Not changed: the god function sizes (decision 5).

### Review of the Clean-to-Messy diff, 2026-12-10

Claude reviewed the diff for the owner, who asked Claude to approve design questions. The owner can still review it by running `diff -r variants/large-clean-codebase/invoicing variants/large-messy-codebase/invoicing`.

- The R1.1 Copy in `_calc_inv` holds the full tax rule inline, with its own tier discount, coupon discount and rate lookup. This matches `docs/degradations.md`.
- `Subscription.preview_renewal` calls the module function `preview_renewal`, which holds R1.4. `reports.py` and `payments.py` reach it through the method.
- The dead `renewal_price` has the same logic as the live `Subscription._rp`. An agent that edits only `renewal_price` changes nothing, which is the intended trap for Task 09.
- The comments state data or constraints. None names a function that does not exist, and none says something false. The docstring of `order_problems` mentions `validate_order`, which is dead. The mention is true and is accepted.
- The god functions have 18 to 117 lines, against 100 to 300 in the spec. This is accepted, as decision 5 says. Padding them would add noise, and their scope already merges several Clean functions.

The diff is approved.
