# 11: Ten reps on the small app

**What to build:** Run the current five Tasks on the current Subject App with 10 reps: 5 Tasks × 2 variants × 10 reps = 100 Runs. With 3 reps the spread inside one Task and variant is larger than the difference between variants. Task 2 on the Clean Variant ranged from 11 to 20 turns. This run gives a usable answer at the small size before the large app exists. A human launches it, because it spends money. The first run cost $2.17 for 30 Runs, so the estimate is about $7.

**Blocked by:** 09, 10

**Status:** resolved

- [x] 100 Runs complete, with the new metrics and saved diffs
- [x] Results go to a separate CSV, so the first 30-row run stays as it is
- [x] `results/findings.md` states whether the Clean vs Messy difference in cost and turns is larger than the spread between reps

## Comments

Run on 2026-12-03 with Claude Code 2.1.333 and Sonnet 5.5. 100 of 100 Runs passed, 0 capped. Each Task and variant has reps 1 to 10. Total cost $17.09: $7.79 for Clean and $9.30 for Messy. That is $0.171 per Run, more than twice the $0.072 per Run of the first run. The $7 estimate was too low.

Clean Runs averaged $0.156, 21.0 turns, 32.7 s, 113,045 input tokens, 8.3 files read and a 48.8-line diff. Messy Runs averaged $0.186, 16.5 turns, 39.0 s, 159,571 input tokens, 3.3 files read and a 57.1-line diff.

For cost, the Clean vs Messy gap is larger than the larger standard deviation on Tasks 3, 4 and 5, where Messy costs more. It is not larger on Tasks 1 and 2. For turns, the gap is larger on Tasks 1 and 4, where Messy takes fewer turns. Details are in `results/findings.md`.

Files:

- `results/small-app-10-reps/results.csv`: 100 rows.
- `results/small-app-10-reps/diffs/<task>/<variant>-rep<N>.diff`: 100 diffs, none empty.
- `results/small-app-10-reps/chart.png` and `results/small-app-10-reps/per_task.md`, made with `python3 -m harness.report --results results/small-app-10-reps/results.csv --chart results/small-app-10-reps/chart.png --table results/small-app-10-reps/per_task.md`.
- `results/results.csv` is unchanged.

How it ran: 10 rounds of `python3 -m harness.run --reps 1 --out results/small-app-10-reps/results.csv --diffs-dir results/small-app-10-reps/diffs`, so a stop leaves every Task and variant with the same number of reps. The subscription quota ran out at 17:27 UTC, after 50 Runs. The 5 Runs of round 6 that hit the quota error were deleted from the CSV with their diffs. The run resumed at 21:51 UTC after the quota reset.

A real Run filled every column of the stream-json parser from ticket 09, so the parser needed no fix.

Left open:

- Files read counts only Read tool calls. 8 Runs on each variant record 0 files read, because the agent read code with Grep or a shell command.
- The agent edits the visible tests in all 100 Runs. These edits add to diff size, but do not change pass or fail.
- The cause of the cost rise since the first run is not verified.
