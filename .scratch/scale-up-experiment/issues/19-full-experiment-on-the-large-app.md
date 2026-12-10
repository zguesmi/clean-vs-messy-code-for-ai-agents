# 19: Full experiment on the large app

**What to build:** The 5 new Tasks, 06 to 10, × 2 variants × the rep count set in ticket 18, about 10 reps, on the large app. That is about 100 Runs. The results CSV and the saved diffs are committed. A human launches it, because it spends money.

**Blocked by:** 18

**Status:** resolved

- [x] All Runs complete, and capped Runs count as completed failures
- [x] Results CSV and saved diffs are committed
- [x] For every failed duplication Run, the saved diff shows which copies the agent missed
- [x] For every failed dead-code Run, the saved diff shows whether the agent edited the dead function
- [x] `results/findings.md` is updated with the large-app results

## Comments

### Stopped on 2026-12-10 at 13:02 UTC

- The quota ran out after 18 of 100 Runs. The runner stopped with exit code 3 and removed the bad row of `10-higher-reminder-fees` clean, rep 2. Every pair has 2 reps, except Task 10 with 1 rep.
- To resume, run the same command after the reset:
  `python3 -m harness.rounds --reps 10 --variants-dir variants-large --tasks-dir tasks-large --out results/large-app/results.csv --diffs-dir results/large-app/diffs`
- Turns above 41 are explained. In the saved streams, `num_turns` is the number of tool calls plus 1: 54 tool calls give 55, and 41 give 42. The agent makes several tool calls in one model response, and `--max-turns 40` limits model responses. The 08 Messy rep 2 Run had 15 model responses. So the cap did not fail, and `turns` counts tool calls, not responses. The report and `GLOSSARY.md` should say so.

### Done on 2026-12-10

- 100 valid Runs, all passed, none capped. 4 Runs cut by the quota were dropped and run again as rep 11. The rule: a Run whose stream holds `usage_limit_reached`, or no assistant event, is not a result.
- No duplication Run failed, so no Copy was missed. No dead-code Run failed. 6 of 10 Messy Runs of Task 09 edited the dead `renewal_price` as well as the live `_rp`.
- `results/findings.md` has the results. Messy cost 14% more per Run and took 51% more turns.
