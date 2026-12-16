# 16: Dead-code and misleading-name Tasks

**What to build:** One or two Tasks where a dead function that looks live, or a function with a misleading name, is the obvious place to edit. A Run that edits only that function fails the Hidden Tests, because the public API never calls it.

**Blocked by:** 15

**Status:** resolved

- [x] Each Task names the Degradation it tests, in the task folder and not in the Task text
- [x] Hidden Tests fail on both untouched variants and pass on the reference solutions
- [x] A reference solution that edits only the dead or misleading function fails the Hidden Tests
- [x] The Clean Variant has no such trap, and its reference solution is the plain edit

## Comments

2026-12-10. Built Tasks 09 and 10, and also Tasks 07 and 08. All checklist items pass. Status is resolved.

Scope. No open ticket covers Tasks 07 and 08, because ticket 17 is wontfix. Ticket 19 needs Tasks 06 to 10, so this ticket builds them. They follow Task 06: one Hidden Test per Copy through its own Entry Point, a `reference_misses_one_copy/messy` that fails only the missed Copy's test, and, for each Copy, a solution that changes the other 3 fails only that Copy's test.

What each Task folder holds: `task.md` with the spec wording and no file or function hints, `degradation.md`, `hidden_tests/`, `reference/clean` and `reference/messy`. Tasks 07 and 08 add `reference_misses_one_copy/messy`. Tasks 09 and 10 add `reference_edits_only_trap/messy`.

| Task | Hidden Tests | Failing solution |
|---|---|---|
| 07 change day counts as used | 4, one per Copy of R2. `cancel` and `pause` check the credit note subtotal, `change_plan` the credit and charge, `deferred_revenue` the amount. 11 April in a 30-day period of 30.00 must leave 19.00, not 20.00. | Misses R2.4 `deferred_revenue` |
| 08 small leftovers count as paid | 4, one per Copy of R3, on one ledger. 0.99 left must not count as open. 1.00 left must stay open. The statement test also checks that the closing balance keeps the 0.99. | Misses R3.4 `customer_statement` |
| 09 loyal subscriber renewal | 2. `renew` and `preview_renewal` over 4 renewals of a 100.00 plan must give 100, 100, 95, 95. | Edits only the dead `renewal_price`. Fails both tests. |
| 10 higher reminder fees | 3, one per level, through `reminders_due`. Fees 0.00, 7.50 and 15.00. The level 1 test passes on the untouched variants and catches a Run that charges for the first reminder. | Edits only `REMINDER_FEES`. Fails the level 2 and level 3 tests. |

Checks, in `tasks/tests/test_large_tasks.py`, for every Task on both large variants:

- Both untouched variants fail the Hidden Tests and pass the visible tests.
- The references pass the Hidden Tests and the visible tests.
- The failing solutions fail exactly the expected Hidden Tests.
- Fake-agent smoke test with `python3 -m runner.run --fake-agent reference` and `--fake-agent do-nothing`, ` --tasks-dir tasks/large`, Tasks 07 to 10. The reference passed on both variants and the do-nothing agent failed on both. Exit code 0.
- The full test suite passes.

Decisions:

1. Task 07 was blocked. 14 visible tests pinned amounts from the old day count, for example "on 11 January 21 days are unused". The harness restores the visible tests before grading, so no Run could pass Task 07. This is a real bug that blocks a Task, so I changed the visible tests in `variants/large-clean-codebase/tests` and `variants/large-messy-codebase/tests`, identically. The 6 files are `test_deferred.py`, `test_customer_facing_helpers.py`, `test_reports_more.py`, `test_subscription_extras.py`, `test_subscription_rules.py` and `test_subscriptions.py`. The tests now hold under both day counts. They keep their cross-checks, such as a quote that must match its change. The test count stays 1,587. Application code did not change, so the line counts stay 13,512 and 13,544. The tests of Tasks 08 to 10 needed no change. The ticket 12 design missed this check for Task 07.
2. Because of those cross-checks, a Run on the Messy Variant passes Task 07 only if it also changes 5 more inline day counts: `make_plan_change`, `_qc`, `credit_curve`, `explain_plan_change` and `_earned_amount`. They are not Copies. The Messy reference changes all 9 places. This makes Task 07 harder on the Messy Variant than Task 06 or 08. It matches "Apply this everywhere" in the Task text. The analysis in ticket 19 must keep it in mind.
3. The Messy references of Tasks 06 and 08 change only the 4 Copies. No visible test ties the other inline checks to the Copies.
4. Task 10's failing solution edits `REMINDER_FEES`, not `calc_reminder`. `calc_reminder` returns the dunning level, so it cannot hold a fee without changing the level, and that breaks the visible tests. Ticket 14 named `REMINDER_FEES` and `reminder_fee` as the edit that fails. The Messy reference changes both the inline table in `reminders_due` and `REMINDER_FEES`, because `reminder_fee` serves the reminder history and `ReminderStep`.
5. In Task 09, the renewal being billed is number `renewal_count + 1`. The discount is on the plan price only, rounded to cents. Add-ons and the setup fee keep their price.
6. Task 08's threshold is "at least 1.00 is open". The Clean reference adds `SMALLEST_OPEN_AMOUNT` to `is_open`, which changes every caller. The Messy reference uses an inline `Decimal("1.00")` in each Copy, in the Messy style.
7. `tasks/tests/test_large_tasks.py` now holds the Copy tables of all duplication Tasks and the Trap tables, so one test function covers each check for every Task.

Turn count of the ticket 15 Messy Run. It recorded 50 Turns with `--max-turns 40` and was not marked capped. Findings, from two small Haiku probes on Claude Code 2.1.341, not experiment Runs:

- At the cap, Claude Code reports `num_turns` as the cap plus 1 and the subtype `error_max_turns`. With `--max-turns 3`, it reported 4. The harness marks such a Run capped. So a single answer can show at most 41.
- A Bash command that runs in the background makes the agent answer again when the command ends. That answer ends in its own `result` event and gets a fresh `--max-turns` budget. `total_cost_usd` counts the whole session. `num_turns`, `duration_ms` and `usage` count only the answer since the previous result.
- The harness read only the last `result` event. For a Run with more than one, it recorded too few Turns, tokens and seconds, and it missed a cap in an earlier answer. The cost was right.

Fix, with tests in `runner/tests/test_agent_command.py`: the harness adds up `num_turns`, `duration_ms` and `usage` over all result events, keeps the last `total_cost_usd`, and marks the Run capped if any result has `error_max_turns`. The agent now runs with `CLAUDE_CODE_DISABLE_BACKGROUND_TASKS=1`. A probe showed that this removes the background option from Bash, so the 40-Turn cap holds for the whole Run. GLOSSARY.md now defines Turn.

Not explained: a single result event can show at most 41, but the old harness recorded 50 from the last one. The raw event stream of that Run was not saved, so I could not check it. A Claude Code version change between Runs is possible but not verified. With the fix, a Run can no longer get a fresh budget, so the cap holds. Ticket 18 should check that no pilot Run has more than 41 Turns. If one does, save its stream and look at it.

Code review on 2026-12-10, changes since 5fe9537. Fixed: a comment line in `runner/run.py` that ran on, "turn" used for an answer where GLOSSARY.md means one model request, a colon used as a connector and a vague "about 12" in the `degradation.md` files, a compound assert in a visible test, and the 4-tuples of the Copy table, now a `Reversal` NamedTuple. Not changed: the visible tests now check relations more than fixed amounts. That is decision 1. Task 10's failing solution edits `REMINDER_FEES`. That is decision 4.
