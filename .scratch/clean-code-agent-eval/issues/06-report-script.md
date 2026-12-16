# 06: Report script

**What to build:** A small script that reads the results CSV and produces one chart comparing the Clean Variant and the Messy Variant on success rate, average cost, and average turns, plus a per-Task markdown table (success rate per Task per variant) for the README. It should be one image suitable for a LinkedIn post.

**Blocked by:** 01

**Status:** resolved

- [x] One chart image with success rate, average cost, average turns, Clean vs Messy
- [x] Per-Task markdown table output
- [x] Empty cost/turn values (fake agent or timeout) are handled without crashing
- [x] Verified against a CSV produced by the fake-agent smoke test

## Comments

Run it with `python3 -m reports.report`. It reads `results/small/3-reps/results.csv` and writes `reports/small/3-reps/chart.png` and `reports/small/3-reps/per_task.md`. It also prints the table. The chart needs matplotlib, listed in `reports/requirements.txt`.

Verified on a CSV from the fake-agent smoke test: one `--fake-agent reference` pass and one `--fake-agent do-nothing` pass, 20 Runs in total. The table shows 50% (1/2) for every Task on both variants. The cost and turns panels show n/a with n=0, because fake agents record no cost or turns.

`reports/tests/test_report.py` tests the aggregation and the table, and checks that the chart file is written. The spec says "No tests for the chart/report script". These tests were requested on purpose, so the spec is overridden here.

Open point: a Run killed at the 15-minute timeout records no cost or turns, so it drops out of the cost and turns averages. The n under each bar shows how many Runs were counted.
