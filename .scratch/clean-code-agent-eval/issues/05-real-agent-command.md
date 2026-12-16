# 05: Real agent command

**What to build:** Wire the real v1 agent into the agent-command seam. It runs Claude Code 2.1.332 headless with Sonnet 5.5 and JSON output, in accept-edits permission mode, with tools limited to the test runner and Python, a 40-turn cap, and a 15-minute wall-clock timeout. Parse cost, turns, and duration from the JSON output into the CSV row. A Run that hits either cap counts as failed with capped=true. If a timeout kill leaves no JSON, cost, turns, and duration are left empty.

**Blocked by:** 01

**Status:** resolved

- [x] Agent command uses Sonnet 5.5, headless, JSON output
- [x] Permissions: edits allowed; shell limited to the test runner and Python; no permission-skipping flags
- [x] 40-turn cap and 15-minute timeout enforced; a capped Run is recorded as failed with capped=true
- [x] cost_usd, turns, duration_s populated from the agent's JSON output
- [x] Switching to another agent (e.g. an open-weight model later) only requires changing the agent command
- [x] Verified with one real Run on Task 1 (costs a few cents)

## Comments

Real Run on 2026-11-30, Task 1 on the Clean Variant, Claude Code 2.1.332: passed, cost_usd 0.068, 12 turns, 17.8 s, capped false.

The harness no longer passes EVAL_TASK or EVAL_VARIANT to any agent. The reference fake agent finds the Task by its text and the variant by the working copy's file layout.

Limit: the agent may run any Python, so it can still read files outside its working copy. The file tools stay inside it.
