# 12: Large Subject App design

**What to build:** A spec addendum for growing the Subject App from about 900 lines to 10k to 30k lines per variant. At that size the agent must search and navigate, so bad names, god functions and flat structure cost turns and lead to wrong edits. The app stays an invoicing library: pure Python, no UI, database or web framework. It grows into nearby areas such as orders, credit notes, subscriptions, payments and reporting.

The addendum holds:

- The module map of the Clean Variant and the Messy Variant.
- The target line count for each variant.
- The Degradation map. It lists the logic that the Messy Variant copies 3 to 4 times, and the dead functions that look live. A dead function looks live when it has a believable name, the same signature as the live one, and no comment saying it is unused.
- The Task list: the duplication Tasks, the dead-code and misleading-name Tasks, and the five current Tasks moved to the large app.

One rule is required. Each duplicated copy must sit behind a different public entry point. For example, the same rounding rule lives separately in invoices, credit notes, subscription renewals and the revenue report. If two copies share one entry point, the Hidden Tests cannot show whether the agent changed both. In the Clean Variant all those entry points call one shared function.

**Blocked by:** None (can start immediately)

**Status:** resolved

- [x] Module map for both variants, with the target line count
- [x] Every duplicated logic block lists its 3 to 4 copies and the public entry point that reaches each copy
- [x] Every dead function lists the live function it imitates and why an agent would pick it
- [x] Task list, with each Task linked to the Degradation it tests
- [x] GLOSSARY.md is updated if new terms appear, for example a term for one duplicated copy
- [x] Reviewed and approved by the owner

## Comments

The addendum is in `.scratch/scale-up-experiment/spec.md`. In short:

- Target: 15,000 lines of application code per variant, with a tolerance of 10%. Visible tests are counted on their own, about 8,000 lines. The Clean Variant has 13 subpackages and 58 modules. The Messy Variant has 8 flat modules.
- Three Duplicated Rules, each with 4 Copies behind 4 Entry Points: R1 tax on one tax category, R2 used days of a partial billing period, R3 an invoice is still open.
- Three dead functions that look live: `renewal_price`, `validate_order` and `credit_note_total`. One new misleading name with a Task: `reminder_fee`, which returns the dunning level.
- 10 Tasks: 06 to 08 test duplication, 09 and 10 test Traps, 01 to 05 are the current Tasks. 10 Tasks × 2 variants × 10 reps = 200 Runs.
- New glossary terms: Duplicated Rule, Copy, Entry Point and Trap.

Open questions for the owner:

1. Tasks 06 to 08 end with "everywhere" and do not name the documents. Should they name them?
2. Task 10 uses `reminder_fee` for a function that returns a level. Keep it, or pick a milder misleading name?
3. Is 15,000 lines the right target, given the hand review of the Clean-to-Messy diff?
4. If ticket 18 shows a cost per Run above $0.70, which Tasks drop to fewer reps first?
5. Task 08: should a leftover under 1.00 also drop out of `Ledger.balance` and the statement closing balance?
6. Should the glossary definition of Subject App drop the word "small"?

Approved on 2026-12-03. The owner delegated the review to Claude. The decisions on the 6 open questions are in the Owner decisions section of the addendum. The main changes: the misleading name is now `calc_reminder`, and Task 08 changes only the open check, not the balance.
