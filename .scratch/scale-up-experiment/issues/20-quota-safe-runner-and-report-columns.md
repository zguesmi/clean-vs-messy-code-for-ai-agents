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

**Status:** resolved

- [x] A runner in `harness/` takes `--reps`, `--out`, `--diffs-dir`, `--variants-dir` and `--tasks-dir`, and runs rounds of 1 rep until every Task and variant pair has that many reps
- [x] The runner detects a quota or rate-limit failure, stops, and removes the bad rows and their diff files itself
- [x] A restart after the quota resets continues from the CSV with no manual cleanup
- [x] The report shows `searches` next to `files_read`
- [x] The report states when one results file mixes the old Read-only `files_read` count with the new count. The new count started at commit 8c8ce30.
- [x] Tested with fake agents, including a fake agent that prints a usage-limit error

## Comments

2026-12-04: Built in `harness/rounds.py`, with report changes in `harness/report.py`.

How to run the runner for the large app pilot, for example 1 Run per Task and variant:

```
python3 -m harness.rounds --reps 1 --variants-dir variants-large --tasks-dir tasks-large --out results/large-app/results.csv --diffs-dir results/large-app/diffs
```

Run it again with the same flags and a higher `--reps` to add Runs. Exit code 0 means every Task and variant has the target Runs. Exit code 3 means a quota stop. Exit code 1 means the harness failed for another reason.

How a quota stop works:

- The runner starts one harness process per Run, with `--reps 1`, in its own process group. A round gives one more Run to each Task and variant with fewer rows than the round number.
- The runner reads the harness log every 15 seconds.
- A log line with `usage limit`, `usage_limit`, `quota` or `limit reached` means the quota is gone. The runner stops the harness at once, so that Run writes no row.
- A log line with `rate limit`, `rate_limit` or `overloaded` can be a retry that recovers. The runner lets that Run finish, then stops.
- After each Run the runner checks the new row. A row is bad when it has no `cost_usd` or 2 turns or fewer, unless a cap stopped it. With a quota sign in the log, a row with no cost is bad even when capped.
- On any sign, the runner removes the bad rows and their diff files, and exits with code 3.
- After the quota resets, run the same command. The runner counts the rows per Task and variant and continues.

Decisions:

- One harness process per Run, not per round. A stop then loses at most the one Run in progress. Every Task and variant still ends within one Run of the others.
- The stop pattern leaves out `agent exited with code`. The harness prints that line for any failing agent, for example one that hit the turn cap. The harness adds the last 500 characters of the agent output to that line, so a quota failure still matches the pattern.
- A good row is never removed, even when the log shows a rate-limit sign. The runner still stops after that Run.
- A row with no cost and `capped` true stays. The harness writes that row when it kills a Run at the 15-minute cap, and it is a real result.
- To stop the harness, the runner sends SIGTERM to its process group. The harness then kills the agent's process group and exits. The harness blocks SIGTERM while it writes a row and its diff, so a stop never leaves half a row. If the harness does not exit in 10 seconds, the runner sends SIGKILL. In that case the agent can keep running. This should not happen, because the harness only waits on the agent.
- The runner also takes `--tasks`, `--variants`, `--agent-command` and `--fake-agent`, like `harness.run`. The two commands share these flags through `add_experiment_arguments` in `harness/run.py`.
- New fake agent `--fake-agent usage-limit`. It prints a 429 `usage_limit_reached` error and a one-turn result, and exits with code 1. The exact text of a real quota failure was not recorded, so the fake agent copies only the 429 and `usage_limit_reached` from the ticket 11 experiment. Check the log of the first real quota stop and add to `QUOTA_PATTERN` if a sign is missing.
- The report adds two per-Task tables, "Files read per Run" and "Searches per Run", after the turns table. The chart is unchanged, because its 2 by 3 grid is full.
- A Run with `files_read` and no `searches` used the old count, because commit 8c8ce30 changed `files_read` and added `searches` together. The report adds a warning when some Runs use the old count. It also adds a warning when all of them do, as in `results/small-app-10-reps/`.

Tests: `tests/test_rounds.py` has 8 tests, all with fake agents. `tests/test_report.py` has 3 new tests.

2026-12-10: Two bad Runs passed the runner in `results/large-app/results.csv`. A third and fourth bad Run had the same gap.

Why the checks missed them:

- `09-loyal-subscriber-renewal` messy rep 2 hit the 5-hour limit mid-Run. The agent exited with code 0 and kept its cost (0.177) and 8 turns. The harness only prints the agent output to the log when the exit code is not 0, so the log had no quota sign. The sign was only in the saved stream, as `"api_error":"usage_limit_reached"` and `You've hit your 5-hour limit`. The row checks (empty cost, 2 turns or fewer) passed it. The same gap let `07-change-day-counts-as-used` messy rep 6 and `09-loyal-subscriber-renewal` clean rep 9 through. The report will count them as normal Runs until someone removes them.
- `08-small-leftovers-count-as-paid` messy rep 5 has only the `system` init event. The harness killed it at the 15-minute cap, so it is `capped` with an empty cost, and the runner treats that row as a real result.

Fix, in `harness/rounds.py`:

- After each Run, the runner reads the saved stream of the new row. The Run is bad when the stream has a quota sign or has no `assistant` event. The runner then removes the row, diff and stream and exits with code 3, as for other quota stops.
- A quota sign counts only in the agent's own events: a `result` event, a synthetic assistant event, or a `rate_limit_event` with status `rejected`. Tool results and model text can quote the same words from code. `QUOTA_PATTERN` is not used on streams, because 78 of 79 saved streams have `rate_limit_event` lines with status `allowed`.
- A real capped Run has assistant events and stays.
- A missing stream file is no evidence, so the Run stays.
- Checked on the 79 saved large-app streams: exactly the 4 streams above are flagged.

New env var `HARNESS_AGENT_TIMEOUT_S` in `harness/run.py` replaces the 15-minute cap. The tests use it to cap a fake agent after 1 second. It is unset in real experiments.

Not fixed: the 3 quota rows and 1 init-only row already in `results/large-app/` need a manual removal before the next report.

Tests: `tests/test_rounds.py` has 6 new tests. The existing fake agents now print an assistant event, as a real agent does.
