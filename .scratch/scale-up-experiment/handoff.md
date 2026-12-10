# Handoff: scale-up experiment

State on 2026-12-10, for the next session. The tickets are in `issues/`. This file holds the decisions and the procedure that the tickets do not record.

## State

| Ticket | State |
|---|---|
| 09 Run metrics and saved diffs | resolved |
| 10 Report for the new metrics | resolved |
| 11 Ten reps on the small app | resolved. 100 Runs, all passed. Messy cost 19% more per Run. See `results/findings.md`. |
| 12 Large Subject App design | resolved. Claude approved it for the owner. See the Owner decisions in `spec.md`. |
| 13 Large Clean Variant | resolved. 13,522 lines of code, 13,142 lines of visible tests, 1,587 tests. See the ticket comments for what ticket 14 must copy. |
| 14 Large Messy Variant | resolved. 13,544 lines (Clean 13,512), 12 Copies and 10 dead functions. Claude reviewed the Clean-to-Messy diff for the owner on 2026-12-10. See the ticket comments for what ticket 15 must know. |
| 15 Duplication Task tracer | resolved. Task 06 in `tasks-large/06-tax-rounding/`. One real Run per variant passed: Clean $0.339 and 28 turns, Messy $0.440 and 50 turns. The Messy Run changed all 4 Copies. Results in `results/large-app/tracer/`. See the ticket comments for ticket 16. |
| 16 Trap Tasks | resolved. Tasks 09 and 10, and also the duplication Tasks 07 and 08, in `tasks-large/`. All 5 Tasks 06 to 10 now exist. Task 07 needed a change to 6 visible test files in both large variants. The harness now adds up Turns over all result events and turns off background tasks. See the ticket comments for ticket 18. |
| 17 Current Tasks on the large app | wontfix. The owner cut the experiment to 100 Runs. Tasks 07 and 08 were built in ticket 16 instead. |
| 18 Pilot | resolved. 0.311 USD per Run. Task 09 was blocked by two visible tests, fixed in 472f6f0. Rep count 10. The pilot Runs count as rep 1. |
| 19 Full experiment | in progress. 87 of 100 Runs done. The quota ran out at 16:39 UTC on 2026-12-10, reset 21:00 UTC. Rerun the command in the ticket comments after the reset, then analyze failures and update results/findings.md. |
| 20 Quota-safe runner and report columns | resolved. `python3 -m harness.rounds` runs rounds and stops on the quota. See the ticket comments. |

## Decisions not in the tickets

- **Locations.** The small app stays in `variants/` and `tasks/` and must not change, because published results depend on it. The large app goes in `variants-large/clean/` and `variants-large/messy/`. Its Tasks go in `tasks-large/`, numbered 06 to 10. Large-app results go in their own folder, for example `results/large-app/`, never in `results/results.csv`.
- **Harness flags.** `--variants-dir variants-large --tasks-dir tasks-large` points the harness at the large app. Commit 8c8ce30 added the flags.
- **Models.** The owner asked for Sonnet subagents for tickets 13 and 14 to save quota. The agent under test stays Sonnet 5.5, as the harness sets it.
- **Cost.** The owner uses a subscription, so there is no cost cap. `cost_usd` is still the main measure. Usage stops when the 5-hour quota runs out. One window held about 50 small-app Runs plus some subagent work.
- **Autonomy.** The owner asked Claude to work through the tickets in subagents up to the final results, and to approve design questions itself.

## Known issues

- **Turn count.** The ticket 15 Messy Run recorded 50 Turns with a cap of 40. A background task gives the agent a new answer with a fresh Turn budget, and the old harness read only the last result event. Ticket 16 fixed both. The 50 itself is not explained, because the stream was not saved. In the pilot, check that no Run has more than 41 Turns.
- **Task 07 is harder on Messy.** Visible tests tie 5 more inline day counts to the Copies, so a Messy Run must change 9 places. See ticket 16, decision 2.
- **Visible tests changed.** Ticket 16 changed 6 visible test files in both large variants so Task 07 can pass. The ticket 15 tracer Runs used the old files.

- **Size.** The Clean Variant has 13,512 lines (13,522 before ticket 14 removed two unused helpers), just above the 13,500 floor. The Messy Variant must stay within 10% of that count. The visible tests are about 13,100 lines, not 8,000.
- **`files_read` changed.** Runs before commit 8c8ce30 counted only Read tool calls. The 100 Runs in `results/small-app-10-reps/` use that old count, which is too low.
- **Cost doubled.** The first run averaged $0.072 per Run and ticket 11 averaged $0.171, on the same Tasks. Claude Code went from 2.1.332 to 2.1.333 between the two runs. The cause is not verified. Do not compare costs across those runs.
- **Edited tests.** The agent edits the visible tests in every Run. The edits add to the diff size, but not to pass or fail, because the harness restores the tests before grading.

## How to run paid Runs

Use the round runner from ticket 20. For the large app, with 2 Runs per Task and variant:

```
python3 -m harness.rounds --reps 2 --variants-dir variants-large --tasks-dir tasks-large --out results/large-app/results.csv --diffs-dir results/large-app/diffs
```

The runner gives one Run to each Task and variant per round. Exit code 0 means done. Exit code 3 means the quota ran out. The runner has already removed the failed rows and their diffs. After the quota resets, run the same command again. It continues from the CSV. Exit code 1 means the harness failed for another reason. Read the log.
