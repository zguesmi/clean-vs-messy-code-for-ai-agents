# Findings

`docs/method.md` has the setup of each experiment and explains how a run works. All costs are API price estimates, not money billed.

## Large app, 13,500 lines: messy code costs 14% more and makes 54% more tool calls

On the large subject app, the messy variant cost $0.310 per run and the clean variant cost $0.272. Messy made 28.4 tool calls per run and clean made 18.5. All 100 runs passed. The agent found every copy of every duplicated rule, so no run failed on a missed copy. Code quality changed the cost and the work of a run, not its result.

### Results

All 100 runs passed. No run hit a cap. The 100 runs cost $29.09 in total: $13.59 for the clean variant and $15.50 for the messy variant.

| Variant | Pass rate | Average cost | Average tool calls | Average duration | Average input tokens | Average output tokens | Average files read | Average searches | Average files changed | Average diff size |
|---|---|---|---|---|---|---|---|---|---|---|
| Clean | 100% (50/50) | $0.272 | 18.5 | 58.1 s | 304,108 | 6,370 | 8.1 | 6.0 | 2.9 | 56.8 lines |
| Messy | 100% (50/50) | $0.310 | 28.4 | 61.4 s | 398,832 | 8,241 | 4.5 | 8.1 | 3.3 | 70.6 lines |

The number of tool calls is the `turns` column of the CSV minus 1, because Claude Code adds 1 for the final answer.

### Is the gap larger than the random variation between reps?

`docs/method.md` explains the check in "Gap or random variation". Each cell shows the mean ± the standard deviation, then min to max, over 10 runs. The standard deviation shows how far the runs typically fall from their mean.

Cost per run in USD:

| Task | Clean | Messy | Messy minus clean | Larger than spread |
|---|---|---|---|---|
| 06 tax rounding, 4 copies | 0.298 ± 0.058, 0.217 to 0.398 | 0.315 ± 0.059, 0.253 to 0.424 | +0.017 (+6%) | No |
| 07 change day counts as used, 4 copies | 0.263 ± 0.033, 0.232 to 0.346 | 0.333 ± 0.040, 0.262 to 0.383 | +0.071 (+27%) | Yes |
| 08 small leftovers count as paid, 4 copies | 0.447 ± 0.046, 0.389 to 0.531 | 0.579 ± 0.076, 0.495 to 0.705 | +0.133 (+30%) | Yes |
| 09 loyal subscriber renewal, dead code | 0.264 ± 0.030, 0.227 to 0.314 | 0.222 ± 0.028, 0.163 to 0.263 | -0.042 (-16%) | Yes |
| 10 higher reminder fees, misleading name | 0.088 ± 0.019, 0.062 to 0.127 | 0.100 ± 0.011, 0.084 to 0.118 | +0.012 (+14%) | No |

Tool calls per run:

| Task | Clean | Messy | Messy minus clean | Larger than spread |
|---|---|---|---|---|
| 06 tax rounding | 17.7 ± 4.9, 10 to 25 | 39.1 ± 4.7, 32 to 46 | +21.4 | Yes |
| 07 change day counts as used | 17.0 ± 4.3, 7 to 23 | 28.8 ± 6.4, 15 to 36 | +11.8 | Yes |
| 08 small leftovers count as paid | 26.8 ± 8.1, 15 to 38 | 50.4 ± 3.9, 43 to 56 | +23.6 | Yes |
| 09 loyal subscriber renewal | 21.8 ± 4.0, 17 to 28 | 12.5 ± 3.9, 5 to 19 | -9.3 | Yes |
| 10 higher reminder fees | 9.1 ± 1.1, 8 to 11 | 11.4 ± 1.8, 9 to 14 | +2.3 | Yes |

On the 3 duplication tasks, messy made 69% to 121% more tool calls, and the gap is larger than the spread on all 3. Cost rose by more than the spread on tasks 07 and 08, by 27% and 30%. On task 06, messy made more than twice the tool calls at about the same cost. Input tokens on task 06 were the same on both variants, 385,008 and 388,527.

### Duplication tasks against the other tasks

Averages per run:

| Tasks | Metric | Clean | Messy | Messy minus clean |
|---|---|---|---|---|
| 06, 07, 08: rule in 4 copies | Cost | $0.336 | $0.409 | +22% |
| 06, 07, 08: rule in 4 copies | Tool calls | 20.5 | 39.4 | +92% |
| 06, 07, 08: rule in 4 copies | Duration | 59.8 s | 80.5 s | +35% |
| 09, 10: trap tasks | Cost | $0.176 | $0.161 | -8% |
| 09, 10: trap tasks | Tool calls | 15.5 | 12.0 | -23% |
| 09, 10: trap tasks | Duration | 55.4 s | 32.6 s | -41% |

The extra cost of messy appears on the duplication tasks. The two trap tasks disagree on cost: messy cost 16% less on task 09 and 14% more on task 10.

### Traps

- **Duplication.** Every messy run of tasks 06, 07 and 08 passed, so every run changed all 4 copies. Task 07 on the messy variant also needs 5 more inline day counts changed, and every run changed them.
- **Dead code.** In task 09, 6 of 10 messy runs edited the dead `renewal_price` as well as the live `Subscription._rp`. No run edited only the dead function. The 6 runs cost $0.235 and made 13.8 tool calls on average. The other 4 cost $0.203 and made 10.5.
- **Dead code in task 06.** All 10 messy runs of task 06 also edited the dead `calc_tax`. The edit is harmless, but it adds to the diff.
- **Misleading name.** In task 10, no messy run edited `calc_reminder`. Every run changed the fee table in `reminders_due`.
- Task 09 is the one task where messy cost less, by 16%, and made 43% fewer tool calls. The cause is not verified.

### Compared with the small app

| App | Clean cost | Messy cost | Messy minus clean | Clean tool calls | Messy tool calls |
|---|---|---|---|---|---|
| Small, about 900 lines, tasks 01 to 05 | $0.156 | $0.186 | +19% | 20.0 | 15.5 |
| Large, about 13,500 lines, tasks 06 to 10 | $0.272 | $0.310 | +14% | 18.5 | 28.4 |

The cost gap did not grow with app size. The tool call gap reversed: on the small app messy made fewer tool calls, and on the large app it made more. Different tasks, a different Claude Code version and a different way to count tool calls make this comparison weak. The count before commit 7b3d2b8 read only the last result event.

### Limits and measurement notes

- All 100 runs passed, so pass rate does not separate the variants. The trap tasks did not trap Sonnet 5.5.
- The messy variant has all 5 degradations at once. The extra cost appears on the duplication tasks, but this run does not separate the copies from the bad names, long functions and flat structure around them.
- The tasks differ by design between the two variants. Task 07 on the messy variant needs 9 edits, against 1 shared function on the clean variant.
- 74 of 100 diffs change files under `tests/`. These edits count in diff size and files changed. They do not affect pass or fail, because the runner restores the visible tests before grading.
- `files_read` counts Read calls and file arguments of shell commands, from commit 8c8ce30. It is not comparable with the small-app run.
- The pilot runs of tasks 06, 07, 08 and 10 count as rep 1. They ran before the runner saved agent streams, so their streams are missing. Their tool call counts use the summed count from commit 7b3d2b8.
- One agent and one model. 10 reps per pair.

## Small app, 900 lines: messy code costs 19% more but makes 23% fewer tool calls

On the small subject app, the messy variant cost $0.186 per run and the clean variant cost $0.156. On 4 of 5 tasks, messy cost more. On 3 of them, the gap is larger than the spread between reps. Messy made fewer tool calls but read more tokens per run.

### Results

All 100 runs passed. No run hit a cap. The 100 runs cost $17.09 in total: $7.79 for the clean variant and $9.30 for the messy variant.

| Variant | Pass rate | Average cost | Average tool calls | Average duration | Average input tokens | Average output tokens | Average files read | Average files changed | Average diff size |
|---|---|---|---|---|---|---|---|---|---|
| Clean | 100% (50/50) | $0.156 | 20.0 | 32.7 s | 113,045 | 4,858 | 8.3 | 4.5 | 48.8 lines |
| Messy | 100% (50/50) | $0.186 | 15.5 | 39.0 s | 159,571 | 5,731 | 3.3 | 3.9 | 57.1 lines |

Input tokens include cache reads and cache writes. Diff size is lines added plus lines removed.

### Is the gap larger than the random variation between reps?

`docs/method.md` explains the check in "Gap or random variation". Each cell shows the mean ± the standard deviation, then min to max, over 10 runs. The standard deviation shows how far the runs typically fall from their mean.

Cost per run in USD:

| Task | Clean | Messy | Messy minus clean | Larger than spread |
|---|---|---|---|---|
| 01 bulk discount | 0.204 ± 0.039, 0.145 to 0.285 | 0.202 ± 0.044, 0.132 to 0.278 | -0.002 | No |
| 02 platinum tier | 0.190 ± 0.033, 0.166 to 0.279 | 0.218 ± 0.033, 0.140 to 0.255 | +0.028 | No |
| 03 product code matching | 0.132 ± 0.026, 0.105 to 0.198 | 0.184 ± 0.034, 0.107 to 0.219 | +0.051 | Yes |
| 04 zero-rated discount tax | 0.177 ± 0.021, 0.143 to 0.212 | 0.217 ± 0.013, 0.202 to 0.239 | +0.040 | Yes |
| 05 late fee after due date | 0.075 ± 0.011, 0.064 to 0.092 | 0.109 ± 0.023, 0.075 to 0.162 | +0.034 | Yes |

Tool calls per run:

| Task | Clean | Messy | Messy minus clean | Larger than spread |
|---|---|---|---|---|
| 01 bulk discount | 29.2 ± 5.2, 19 to 38 | 17.3 ± 4.3, 10 to 23 | -11.9 | Yes |
| 02 platinum tier | 25.5 ± 2.2, 21 to 28 | 23.0 ± 6.2, 6 to 28 | -2.5 | No |
| 03 product code matching | 21.0 ± 5.1, 12 to 28 | 20.4 ± 6.5, 4 to 27 | -0.6 | No |
| 04 zero-rated discount tax | 18.6 ± 3.0, 12 to 23 | 9.8 ± 0.8, 8 to 11 | -8.8 | Yes |
| 05 late fee after due date | 5.8 ± 3.4, 4 to 13 | 6.8 ± 2.0, 4 to 10 | +1.0 | No |

For cost, the gap is larger than the spread on tasks 3, 4 and 5, and in all three messy costs more. On tasks 1 and 2 it is not. For tool calls, the gap is larger than the spread on tasks 1 and 4, and in both messy makes fewer tool calls. In every row the min to max ranges of the two variants overlap, except tool calls on task 4.

### Likely cause

Not verified. The messy variant has 4 files and the clean variant has 13. On the messy variant, the agent opens fewer, larger files, so it makes fewer tool calls but sends more tokens per call. Messy averaged 41% more input tokens per run, and cost follows input tokens more than tool calls.

### Limits and measurement notes

- Files read counts only Read tool calls. Files the agent reads with Grep or with a shell command such as `cat` are not counted. 8 runs on each variant record 0 files read. The files read numbers are a lower bound.
- The cost per run rose from $0.072 in the first 3-rep run to $0.171 in this run, on the same tasks and variants. Claude Code changed from 2.1.332 to 2.1.333 between the two runs. The cause of the rise is not verified, so do not compare costs across the two runs.
- The agent edits the visible tests. All 100 diffs change files under `tests/`. These edits count in diff size and files changed. They do not affect pass or fail, because the runner puts back the original visible tests before grading.
- All runs passed, so pass rate does not separate the variants on these tasks.
- One agent and one model.

## First try on the small app: 3 reps are too few to show a difference

The first run used the small subject app, the same 5 tasks and 3 reps: 30 runs. All passed. Messy cost $0.075 per run and clean cost $0.070. The 7% gap is within the spread between reps. The 10-rep run above replaces this one. Do not compare costs between the two, because the cost per run more than doubled for a reason that is not verified. Raw data is in `results/small/3-reps/results.csv`.
