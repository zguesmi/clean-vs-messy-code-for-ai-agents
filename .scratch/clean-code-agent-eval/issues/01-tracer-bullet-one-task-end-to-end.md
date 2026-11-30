# 01: Tracer bullet: one Task end-to-end on a tiny Clean Variant

**What to build:** The thinnest complete path through the experiment. A minimal Clean Variant of the Subject App (line items and invoice totals only) with a visible test suite, plus Task 1 (a feature) with its Hidden Tests and a reference solution. A single harness script loops over Task × variant × rep. Each Run copies the variant to a fresh temp dir, invokes the agent command, copies in the Hidden Tests, runs the visible and hidden tests, and appends one row to the results CSV. The agent command is a single swappable seam. Two fake agents prove the plumbing without spending money: one applies the reference solution and one does nothing. See spec: `.scratch/clean-code-agent-eval/spec.md`.

**Blocked by:** None (can start immediately)

**Status:** resolved

- [x] Minimal Clean Variant exposes a public API; its visible tests pass
- [x] Task 1 is a plain-language request with no file or function hints
- [x] Task 1's Hidden Tests call only the public API, fail on the untouched Clean Variant, and pass with the reference solution applied
- [x] Hidden Tests live outside the variant and are copied in only after the agent finishes
- [x] Every Run starts from an untouched copy of the variant; the original variant is never modified
- [x] The agent command is configurable in one place
- [x] With the reference-solution fake agent, the Run is recorded as passed; with the do-nothing fake agent, as failed
- [x] The CSV row contains: task, variant, rep, passed, hidden_passed, visible_passed, cost_usd, turns, duration_s, capped (cost/turns empty for fake agents is fine)
- [x] A Run passes only if both the Hidden Tests and the visible tests pass
