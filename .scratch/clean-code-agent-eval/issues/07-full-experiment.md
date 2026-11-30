# 07: Full experiment

**What to build:** Execute the full experiment: 5 Tasks × 2 variants × 3 reps = 30 Runs with the real agent command, producing the final results CSV committed to the repo. A human launches it, since it spends money (estimated $3–15).

**Blocked by:** 04, 05

**Status:** resolved

- [x] All 30 Runs completed (capped Runs count as completed failures)
- [x] Results CSV has 30 rows and is committed
- [ ] Spot-check: at least one passed and one failed Run inspected manually for sanity

## Comments

Full run on 2026-11-30: 30 of 30 Runs passed, 0 capped, total cost $2.17. Clean Runs averaged $0.070, 12.4 turns and 21.4 s. Messy Runs averaged $0.075, 9.9 turns and 17.9 s.

Spot-check not done. No Run failed, so there is no failed Run to inspect. The harness deletes each working copy after its Run, so a passed Run cannot be inspected now either.

Every Task passed on both variants, so pass rate does not separate the variants with these Tasks and this agent.

Closed on 2026-11-30 with the spot-check open, by the owner's decision.
