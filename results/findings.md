# Findings

## 2026-12-03: with 10 reps, the Messy Variant costs 19% more per Run on the small app

On the same Subject App as the first run, the Messy Variant cost $0.186 per Run and the Clean Variant cost $0.156. On 4 of 5 Tasks, Messy cost more. On 3 of them, the gap is larger than the spread between reps. Messy took fewer turns but read more tokens per Run.

### Setup

- Agent: Claude Code 2.1.333 with Sonnet 5.5, 40-turn cap, 15-minute timeout.
- Subject App, Tasks and variants are the same as in the 2026-11-30 run.
- 5 Tasks, 2 variants, 10 reps: 100 Runs. Raw data is in `results/small-app-10-reps/results.csv`. Each Run's diff is in `results/small-app-10-reps/diffs/`. The chart is `results/small-app-10-reps/chart.png`. The per-Task table with min, max and standard deviation is `results/small-app-10-reps/per_task.md`.
- The run stopped once at 50 Runs because the subscription quota ran out. The 5 Runs that hit the quota error were deleted from the CSV and run again after the quota reset.

### Results

All 100 Runs passed. No Run hit a cap. The 100 Runs cost $17.09 in total: $7.79 for Clean and $9.30 for Messy.

| Variant | Pass rate | Average cost | Average turns | Average duration | Average input tokens | Average output tokens | Average files read | Average files changed | Average diff size |
|---|---|---|---|---|---|---|---|---|---|
| Clean | 100% (50/50) | $0.156 | 21.0 | 32.7 s | 113,045 | 4,858 | 8.3 | 4.5 | 48.8 lines |
| Messy | 100% (50/50) | $0.186 | 16.5 | 39.0 s | 159,571 | 5,731 | 3.3 | 3.9 | 57.1 lines |

Input tokens include cache reads and cache writes. Diff size is lines added plus lines removed.

### Is the gap larger than the spread between reps?

The test: the difference between the two means is larger than the larger of the two standard deviations. Each cell shows mean, standard deviation and min to max over 10 Runs.

Cost per Run in USD:

| Task | Clean | Messy | Messy minus Clean | Larger than spread |
|---|---|---|---|---|
| 01 bulk discount | 0.204, sd 0.039, 0.145 to 0.285 | 0.202, sd 0.044, 0.132 to 0.278 | -0.002 | No |
| 02 platinum tier | 0.190, sd 0.033, 0.166 to 0.279 | 0.218, sd 0.033, 0.140 to 0.255 | +0.028 | No |
| 03 product code matching | 0.132, sd 0.026, 0.105 to 0.198 | 0.184, sd 0.034, 0.107 to 0.219 | +0.051 | Yes |
| 04 zero-rated discount tax | 0.177, sd 0.021, 0.143 to 0.212 | 0.217, sd 0.013, 0.202 to 0.239 | +0.040 | Yes |
| 05 late fee after due date | 0.075, sd 0.011, 0.064 to 0.092 | 0.109, sd 0.023, 0.075 to 0.162 | +0.034 | Yes |

Turns per Run:

| Task | Clean | Messy | Messy minus Clean | Larger than spread |
|---|---|---|---|---|
| 01 bulk discount | 30.2, sd 5.2, 20 to 39 | 18.3, sd 4.3, 11 to 24 | -11.9 | Yes |
| 02 platinum tier | 26.5, sd 2.2, 22 to 29 | 24.0, sd 6.2, 7 to 29 | -2.5 | No |
| 03 product code matching | 22.0, sd 5.1, 13 to 29 | 21.4, sd 6.5, 5 to 28 | -0.6 | No |
| 04 zero-rated discount tax | 19.6, sd 3.0, 13 to 24 | 10.8, sd 0.8, 9 to 12 | -8.8 | Yes |
| 05 late fee after due date | 6.8, sd 3.4, 5 to 14 | 7.8, sd 2.0, 5 to 11 | +1.0 | No |

For cost, the gap is larger than the spread on Tasks 3, 4 and 5, and in all three Messy costs more. On Tasks 1 and 2 it is not. For turns, the gap is larger than the spread on Tasks 1 and 4, and in both Messy takes fewer turns. In every row the min to max ranges of the two variants overlap, except turns on Task 4.

### Likely cause

Not verified. The Messy Variant has 4 files and the Clean Variant has 13. On Messy, the agent opens fewer, larger files, so it takes fewer turns but sends more tokens per turn. Messy averaged 41% more input tokens per Run, and cost follows input tokens more than turns.

### Limits and measurement notes

- Files read counts only Read tool calls. Files the agent reads with Grep or with a shell command such as `cat` are not counted. 8 Runs on each variant record 0 files read. The files read numbers are a lower bound.
- The cost per Run rose from $0.072 in the 2026-11-30 run to $0.171 in this run, on the same Tasks and variants. Claude Code changed from 2.1.332 to 2.1.333 between the two runs. The cause of the rise is not verified, so do not compare costs across the two runs.
- The agent edits the visible tests. All 100 diffs change files under `tests/`. These edits count in diff size and files changed. They do not affect pass or fail, because the harness puts back the original visible tests before grading.
- All Runs passed, so pass rate does not separate the variants on these Tasks.
- One agent and one model.

## 2026-11-30: at about 900 lines, code quality makes no measurable difference for Sonnet 5.5

The Clean Variant and the Messy Variant cost about the same per Run. On this Subject App, the Degradations did not make the agent spend more.

### Setup

- Agent: Claude Code 2.1.332 with Sonnet 5.5, 40-turn cap, 15-minute timeout.
- Subject App: the Clean Variant has 924 lines in 13 files. The Messy Variant has 857 lines in 4 files. Both counts exclude tests.
- 5 Tasks, 2 variants, 3 reps: 30 Runs. Raw data is in `results/results.csv`.

### Results

All 30 Runs passed. No Run hit a cap. The 30 Runs cost $2.17 in total.

| Variant | Average cost | Average turns | Average duration |
|---|---|---|---|
| Clean | $0.070 | 12.4 | 21.4 s |
| Messy | $0.075 | 9.9 | 17.9 s |

Average of the 3 Runs per Task:

| Task | Clean cost | Messy cost | Clean turns | Messy turns |
|---|---|---|---|---|
| 01 bulk discount | $0.057 | $0.074 | 11.7 | 7.7 |
| 02 platinum tier | $0.073 | $0.098 | 15.0 | 18.7 |
| 03 product code matching | $0.089 | $0.062 | 15.7 | 6.0 |
| 04 zero-rated discount tax | $0.081 | $0.075 | 12.0 | 7.7 |
| 05 late fee after due date | $0.049 | $0.065 | 7.7 | 9.3 |

The Messy Variant cost more on Tasks 1, 2 and 5 and less on Tasks 3 and 4. The spread inside one Task and variant is larger than the gap between variants. For example, Task 2 on the Clean Variant took between 11 and 20 turns. With 3 reps, the 7% gap in average cost is within noise.

The chart `results/per-task-avg.png` shows the averages per Task.

### Likely cause

The whole Subject App fits in what the agent reads in a few turns. The agent does not have to search, so names and structure matter little. The Messy Variant has fewer files to open, which may explain why it often took fewer turns.

### Limits

- 3 reps per Task and variant is too few to detect a small gap in cost.
- One agent and one model.
- The harness deletes each working copy after its Run, so the agent's changes were not inspected.

### Next step to test

Run the same comparison on a much larger Subject App, about 10,000 to 30,000 lines, where the agent cannot read every file. Use about 10 reps per Task and variant.
