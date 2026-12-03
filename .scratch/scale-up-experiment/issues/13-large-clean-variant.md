# 13: Large Clean Variant

**What to build:** The Clean Variant grown to the size and module map in the ticket 12 addendum. The current public API stays, so the current Tasks and Hidden Tests still apply. A visible test suite covers the new areas through the public API only.

**Blocked by:** 12

**Status:** ready-for-agent

- [ ] Line count is inside the target range from ticket 12
- [ ] Module map matches ticket 12
- [ ] Every logic block that ticket 12 marks for duplication exists once, in one shared function called by every entry point
- [ ] The visible test suite passes and calls only the public API
- [ ] The current five Hidden Tests still fail on the untouched variant

## Comments

Stopped on 2026-12-03 before the quota ran out. All work so far is committed, in 4 commits from a1f2735 to 1e02e4a.

- Done: the core, customers, catalog, tax, discounts, documents, invoices, credit notes, orders, subscriptions and payments packages. Each has visible tests.
- Not done: the reporting package, and the rest of the rendering package. The rendering package has `layout`, `invoice_text` and `credit_note_text`.
- Size: 2,880 lines of application code against a target of 13,500 to 16,500, and 3,402 lines of visible tests against about 8,000. The finished packages came out well below their line budgets in `spec.md`. To meet the target, add depth with real business rules. Do not pad.
- Not checked yet: R1, R2 and R3 each in one place, the full visible suite, the five current Hidden Tests failing on the untouched variant, and the code review.
- Next step: run a Sonnet subagent with the same instructions to finish the remaining packages, then deepen every package to the line target.
