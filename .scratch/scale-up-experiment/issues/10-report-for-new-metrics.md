# 10: Report for the new metrics

**What to build:** The report script shows the new metrics and the spread inside each Task and variant. A reader can see whether the difference between variants is larger than the noise between reps.

**Blocked by:** 09

**Status:** resolved

- [x] The chart adds average input tokens, average files read and average diff size, Clean vs Messy
- [x] The per-Task table shows min, max and standard deviation of cost and turns for each Task and variant
- [x] Rows without the new columns, such as the first 30 Runs, are handled without crashing
- [x] Verified on a CSV from the fake-agent smoke test

## Comments

Built in `reports/report.py`:

- The chart is now one 4:5 portrait PNG with six panels in two rows. The top row is unchanged: success rate, average cost and average turns. The bottom row adds average input tokens, average files read and average diff size, Clean vs Messy. Diff size is lines added plus lines removed. Each bar shows n under it. Each average leaves out empty cells, so a panel shows n/a with n=0 when no Run recorded the value.
- The table file now has three sections. "Success rate" is the old per-Task table. "Cost per Run in USD" and "Turns per Run" show one cell per Task and variant, for example `0.070 (0.026 to 0.104, sd 0.019, n=15)`. That is the mean, then min to max, the sample standard deviation and n. With one Run the standard deviation is n/a. Each table has an "All Tasks" row.
- Rows from before the new columns, such as the first 30 Runs in `results/small/3-reps/results.csv`, count as empty for the new columns. They do not crash the report. On that file the three new panels show n/a.

How to run it:

```
python3 -m reports.report
python3 -m reports.report --results PATH --chart PATH --table PATH
```

Verified on a CSV from the fake-agent smoke test, written to a temp folder: two `--fake-agent reference` reps and one `--fake-agent do-nothing` rep, 30 Runs. Success rate is 67% for both variants. Cost, turns, input tokens and files read show n/a with n=0, because fake agents record none of them. Diff size shows 9 lines for Clean and 13 for Messy, n=15 each. The do-nothing Runs count as 0 lines.

Left open:

- The table does not show the spread of input tokens, files read or diff size. The ticket asks only for cost and turns. Add more `spread_table` sections in `report_tables` if a reader needs them.
- The diff size average counts Runs that changed nothing as 0 lines. That is right for the do-nothing agent. For real Runs it means a failed Run that gave up early pulls the average down.
