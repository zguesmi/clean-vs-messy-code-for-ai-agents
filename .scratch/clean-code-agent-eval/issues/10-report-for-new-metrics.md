# 10: Report for the new metrics

**What to build:** The report script shows the new metrics and the spread inside each Task and variant. A reader can see whether the difference between variants is larger than the noise between reps.

**Blocked by:** 09

**Status:** ready-for-agent

- [ ] The chart adds average input tokens, average files read and average diff size, Clean vs Messy
- [ ] The per-Task table shows min, max and standard deviation of cost and turns for each Task and variant
- [ ] Rows without the new columns, such as the first 30 Runs, are handled without crashing
- [ ] Verified on a CSV from the fake-agent smoke test
