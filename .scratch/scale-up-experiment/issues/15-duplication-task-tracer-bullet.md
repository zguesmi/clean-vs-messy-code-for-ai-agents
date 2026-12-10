# 15: Duplication Task, tracer bullet

**What to build:** One Task that changes logic the Messy Variant holds in 3 to 4 copies, run end to end on the large variants. The Hidden Tests reach every copy through its own public entry point, so a Run that misses one copy fails. This proves the full path before more Tasks are written: Task text, Hidden Tests, reference solutions, harness, saved diff and report.

**Blocked by:** 09, 14

**Status:** resolved

- [x] Task text is worded like a real user request, with no file or function hints
- [x] Hidden Tests have one test per copy, and each test fails if only that copy is left unchanged
- [x] Hidden Tests fail on both untouched variants and pass on the reference solution for each variant
- [x] A reference solution that changes all but one copy fails the Hidden Tests
- [x] The fake-agent smoke test passes on the large variants
- [x] One real Run per variant completes, and its saved diff shows which copies the agent changed

## Comments

2026-12-10. Built Task 06 in `tasks-large/06-tax-rounding/`. All checklist items pass. Status is resolved.

What the Task folder holds:

- `task.md`: the request from the spec, word for word. It names no file or function.
- `degradation.md`: the Degradation it tests (R1, 4 Copies) and which Hidden Test covers which Copy. The agent never sees this file.
- `hidden_tests/test_tax_rounding.py`: 4 tests, one per Copy. R1.1 `Invoice.totals`, R1.2 `credit_invoice` then `CreditNote.totals`, R1.3 `Order.totals`, R1.4 `Subscription.preview_renewal`.
- `reference/clean`: `tax/calculation.py`, with a new `round_tax`. `reference/messy`: `invoice.py`, `orders.py` and `subscriptions.py`, one rounding call per Copy.
- `reference_misses_one_copy/messy`: the Messy reference without the R1.4 change.

Checks, in `tests/test_large_tasks.py`:

- Both untouched variants fail all 4 Hidden Tests, and their visible tests pass.
- The reference passes the Hidden Tests and the visible tests on both variants.
- `reference_misses_one_copy` fails only the R1.4 test.
- For each of the 4 Copies, a solution that changes the other 3 fails only that Copy's test.
- Fake-agent smoke test: `python3 -m harness.run --fake-agent reference` and `--fake-agent do-nothing` with `--variants-dir variants-large --tasks-dir tasks-large`. The reference passed on both variants and the do-nothing agent failed on both. The full test suite passes, 91 tests.

Decisions:

1. Each Hidden Test checks two ties. 1.50 at 19% is 0.285 and must become 0.28. 2.50 at 7% is 0.175 and must become 0.18. The first catches "ties up", the old rule. The second catches "ties down" and cutting off the third decimal.
2. The R1.2 test credits 2 of 3 lines, as ticket 14 asked. A Run that changes only R1.1 then gets no `CreditNoteError`, so only the R1.2 test fails.
3. The R1.4 test uses two subscriptions, one per tax category, because a plan has one tax category.
4. The partial solution misses R1.4. The renewal preview is the Copy least like an invoice, so a real Run is most likely to miss it.
5. The fake reference agent now looks for Tasks in `tasks/` and `tasks-large/`, and for variants in `variants/` and `variants-large/`. The four variants have different file layouts, so the layout still names one variant.
6. Each new Task folder records its Degradation in `degradation.md`, as the spec asks.
7. The partial solutions for Copies R1.1 to R1.3 are built in the test by text replacement on the Messy reference. The test asserts that the text to replace exists, so a changed reference fails the test.
8. No change to `variants-large/` was needed.

The round runner cannot run a fake-agent smoke test. It treats a row without `cost_usd` as a quota failure, removes it and exits with code 3. The fake agents print no cost. Use `harness.run` for fake-agent checks.

Real Runs, one per variant, with `python3 -m harness.rounds --reps 1 --variants-dir variants-large --tasks-dir tasks-large --tasks 06-tax-rounding --out results/large-app/tracer/results.csv --diffs-dir results/large-app/tracer/diffs`. Exit code 0.

| Variant | Passed | cost_usd | Turns | Files read | Searches | Files changed | Lines added/removed |
|---|---|---|---|---|---|---|---|
| Clean | yes | 0.339 | 28 | 9 | 9 | 3 | 42/8 |
| Messy | yes | 0.440 | 50 | 8 | 16 | 6 | 102/12 |

Copies the agent changed, from the saved diffs:

- Messy: all 4 Copies, R1.1 and R1.2 in `invoice.py`, R1.3 in `orders.py`, R1.4 in `subscriptions.py`. It added `rnd_tax` to `utils.py`. It also changed the dead `calc_tax` and `net_from_gross` in `models.py`. The edit to the dead function changed no result.
- Clean: the one shared place, `tax_lines` in `tax/calculation.py`, through a new `round_tax` in `core/money.py`. It also changed `net_from_gross`.
- Both agents changed `net_from_gross`, which takes the tax out of a gross price. The Hidden Tests do not cover it. The Task text says "everywhere we calculate tax", so the change is reasonable.
- Both agents added a test file, `tests/test_tax_rounding.py`. The harness replaces the visible tests before grading.

The report runs on the tracer CSV. It wrote `results/large-app/tracer/per_task.md` and `chart.png`.

For ticket 16:

- The Messy Run took 50 turns, above the 40-turn cap, and was not marked capped. `num_turns` may count something other than the turns `--max-turns` counts. Not verified. Check it before ticket 18 relies on the cap.
- Use `tests/test_large_tasks.py` for the new Tasks. Add each Task to `TASKS` there.
- The dead `calc_tax` attracted an edit in this Task too. Task 09 and 10 Traps will compete with it.

Code review on 2026-12-10, changes since ddbe585. Fixed: a colon used as a connector in this comment, a long line and an unclear sentence in `apply_reference.py`, and an unclear count check in `tests/test_large_tasks.py`. Not changed: the reference files are whole copies of the variant files, because the harness copies whole files, as in `tasks/`. The untracked files in `results/` are not from this ticket.
