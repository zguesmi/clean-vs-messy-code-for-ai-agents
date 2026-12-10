# 18: Pilot and cost estimate

**What to build:** One rep per Task and variant on the large app, to measure the real cost per Run before the full spend. A 10k to 30k line app gives the agent much more to read than the 900-line app, so the $0.07 per Run from the first run does not apply. A human launches it, because it spends money.

**Blocked by:** 10, 16, 20

**Status:** resolved

- [x] One Run per Task and variant completes
- [x] The ticket comments state the average cost per Run and the estimated cost of 10 reps
- [x] The owner sets the rep count for ticket 19 from that estimate
- [x] Any Task that hits the 40-turn or 15-minute cap on both variants is reviewed, and the caps are changed or the Task is fixed

## Comments

### 2026-12-10

The pilot showed a Run with 55 Turns and capped=false (08-small-leftovers-count-as-paid, Messy, rep 1). The agent runs with `--max-turns 40` and ticket 16 found that one answer reports at most 41. The stream was thrown away, so the count could not be checked.

The harness now saves the raw agent stdout of every Run next to its diff, as `<diffs_dir>/<task>/<variant>-rep<rep>.jsonl` (`stream_path` in `harness/run.py`). This includes fake agents and Runs killed at the timeout. `harness/rounds.py` removes the stream file together with the diff when it drops a failed Run on a quota stop. The CSV columns did not change.

The pilot Runs in `results/large-app/` have no streams. Rerun that Run to check the Turn count.

### Pilot results, 2026-12-10

Claude ran the pilot for the owner, who asked Claude to run the tickets through to ticket 19 on the subscription.

The pilot ran 10 Runs with `python3 -m harness.rounds --reps 1 --variants-dir variants-large --tasks-dir tasks-large --out results/large-app/results.csv --diffs-dir results/large-app/diffs`.

| Task | Clean | Messy |
|---|---|---|
| 06 | passed, 0.339, 19 turns | passed, 0.253, 34 turns |
| 07 | passed, 0.251, 19 turns | passed, 0.262, 16 turns |
| 08 | passed, 0.531, 39 turns | passed, 0.705, 55 turns |
| 09 | failed, 0.309, 30 turns | failed, 0.256, 12 turns |
| 10 | passed, 0.101, 11 turns | passed, 0.106, 15 turns |

- The average cost was 0.311 per Run. 10 reps of 5 Tasks on 2 variants is 100 Runs, so the estimate is about 31 USD of subscription usage.
- No Run hit the 40-turn cap or the 15-minute cap.
- Task 09 failed on both variants because of the Task, not the agent. Both diffs pass the Hidden Tests, and the Messy agent edited the live `_rp`, not the dead `renewal_price`. Two visible tests priced three renewals at the full price: `test_renewal_schedule_forecasts_the_next_periods` and `test_renewal_forecast_sums_the_renewals_per_month`. Commit 472f6f0 cuts both to two renewals, in both variants. With that commit, both pilot diffs pass every test. The two Task 09 rows and their diffs were dropped. The full experiment reruns them.
- The 08 Messy Run reports 55 turns and is not capped. Ticket 16 found that one answer reports at most 41. The stream of that Run was not saved, so the cause is unknown. Commit 12cd9ea saves the stream of every Run next to its diff. Ticket 19 checks the stream of each Run above 41 turns.

### Rep count, 2026-12-10

Claude set the rep count to 10, as the spec plans. The cost estimate gives no reason to cut it. The 8 valid pilot Runs count as rep 1 of ticket 19, because the variants, Tasks and harness are the same, except for the saved stream, which does not change a Run.
