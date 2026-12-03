# 20: Quota-safe runner and report columns

**What to build:** A runner in the repo that runs an experiment in rounds and stops cleanly when the subscription quota runs out. The report also shows the `searches` column. Today the round runner exists only as a throwaway script in a scratchpad folder, so a new session cannot use it.

The ticket 11 run showed why the runner matters. When the quota runs out, the agent fails with a 429 and `usage_limit_reached`. The harness records those failures as real failed Runs. On 2026-12-03 the quota ran out after 50 Runs. The cleanup removed 5 bad rows and their diffs by hand.

The throwaway script did this:

- It runs `python3 -m harness.run --reps 1` in a loop, one round over every Task and variant, until every pair has N reps. If the run stops early, every pair then has the same number of reps.
- It runs each round in its own process group (`setsid`).
- It watches the round log and the CSV every 15 seconds.
- It stops on any of these signs:
  - A log line that matches `usage limit|rate limit|rate_limit|quota|overloaded|agent exited with code|limit reached`.
  - A row with empty `cost_usd`.
  - A row with 2 turns or fewer.
- On a stop, it kills the process group and exits with code 3.
- A human then deletes the bad rows and their diffs, and restarts the runner after the quota resets.

**Blocked by:** None (can start immediately)

**Status:** ready-for-agent

- [ ] A runner in `harness/` takes `--reps`, `--out`, `--diffs-dir`, `--variants-dir` and `--tasks-dir`, and runs rounds of 1 rep until every Task and variant pair has that many reps
- [ ] The runner detects a quota or rate-limit failure, stops, and removes the bad rows and their diff files itself
- [ ] A restart after the quota resets continues from the CSV with no manual cleanup
- [ ] The report shows `searches` next to `files_read`
- [ ] The report states when one results file mixes the old Read-only `files_read` count with the new count. The new count started at commit 8c8ce30.
- [ ] Tested with fake agents, including a fake agent that prints a usage-limit error
