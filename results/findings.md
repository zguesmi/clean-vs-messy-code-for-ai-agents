# Findings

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
