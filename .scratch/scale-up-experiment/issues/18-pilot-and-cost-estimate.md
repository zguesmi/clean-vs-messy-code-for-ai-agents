# 18: Pilot and cost estimate

**What to build:** One rep per Task and variant on the large app, to measure the real cost per Run before the full spend. A 10k to 30k line app gives the agent much more to read than the 900-line app, so the $0.07 per Run from the first run does not apply. A human launches it, because it spends money.

**Blocked by:** 10, 16, 20

**Status:** ready-for-human

- [ ] One Run per Task and variant completes
- [ ] The ticket comments state the average cost per Run and the estimated cost of 10 reps
- [ ] The owner sets the rep count for ticket 19 from that estimate
- [ ] Any Task that hits the 40-turn or 15-minute cap on both variants is reviewed, and the caps are changed or the Task is fixed

## Comments

### 2026-12-10

The pilot showed a Run with 55 Turns and capped=false (08-small-leftovers-count-as-paid, Messy, rep 1). The agent runs with `--max-turns 40` and ticket 16 found that one answer reports at most 41. The stream was thrown away, so the count could not be checked.

The harness now saves the raw agent stdout of every Run next to its diff, as `<diffs_dir>/<task>/<variant>-rep<rep>.jsonl` (`stream_path` in `harness/run.py`). This includes fake agents and Runs killed at the timeout. `harness/rounds.py` removes the stream file together with the diff when it drops a failed Run on a quota stop. The CSV columns did not change.

The pilot Runs in `results/large-app/` have no streams. Rerun that Run to check the Turn count.
