# Spec: Clean code vs coding-agent performance experiment

Status: ready-for-agent

## Problem Statement

I believe codebase cleanliness strongly affects how well coding agents perform, but I have no evidence of my own to back that claim. I want to share a credible, reproducible result on LinkedIn showing how much a messy codebase costs a coding agent in money and effort. The main measure is cost per Run. Turns and duration support it. Success rate only checks that the agent finished the same work on both variants. The goal is not to make the agent fail: a Task that passes on both variants is a valid data point for the cost comparison. Existing benchmarks are heavy, rigid, and not designed to isolate code quality as the only variable. I need the simplest possible experiment that still survives scrutiny from technical readers, starting with Claude and later extensible to open-weight models.

## Solution

Build one small invoicing library (the Subject App) in two behaviorally equivalent variants: a Clean Variant and a Messy Variant that differs only through deliberate Degradations. Give a coding agent the same five Tasks on each variant, three Runs per Task per variant, each Run starting from an untouched copy. Grade each Run with Hidden Tests the agent never sees, plus the visible test suite to catch regressions. Record success, cost, turns, and duration per Run in a CSV, produce one chart comparing the variants, and publish everything in a public repository so anyone can reproduce it.

## User Stories

1. As the experimenter, I want a single small Subject App in a domain everyone understands, so that LinkedIn readers grasp the setup instantly.
2. As the experimenter, I want the Subject App written from scratch for this experiment, so that no model has seen it in training data.
3. As the experimenter, I want the Subject App to be a pure-Python library with no UI, database, or web framework, so that setup is trivial and runs are fast.
4. As the experimenter, I want the Subject App to cover customers, line items, pricing, discounts, tax, and invoice totals, so that it has enough business rules to be meaningfully degraded.
5. As the experimenter, I want the Subject App to be roughly 1k lines of code, so that it is realistic but cheap per Run.
6. As the experimenter, I want a Clean Variant following clean-code standards, so that it represents the "good codebase" condition.
7. As the experimenter, I want a Messy Variant derived by degrading the Clean Variant, so that I control exactly which flaws exist.
8. As the experimenter, I want the Degradations limited to bad names, god functions, duplication, dead code, and flat structure, so that the mess resembles realistic legacy code.
9. As the experimenter, I want misleading comments excluded from the Degradations, so that readers cannot dismiss the result as sabotage.
10. As the experimenter, I want both variants to expose an identical public API, so that one set of tests applies to both.
11. As the experimenter, I want Degradations confined to internals, so that the public API stays the same while the internals differ.
12. As the experimenter, I want a visible test suite that passes on both variants, so that Behavioral Equivalence is proven, not assumed.
13. As the experimenter, I want to review the Clean-to-Messy diff once by hand, so that I can vouch it looks like realistic legacy code.
14. As the experimenter, I want five Tasks (three features, two bug fixes), so that results are not driven by a single lucky or unlucky Task.
15. As the experimenter, I want each Task to target logic the Degradations make harder to locate or change, so that the experiment actually exercises the effect being measured.
16. As the experimenter, I want the two bug-fix Tasks to have the bug present in both variants, so that the bug fix is the same Task on each.
17. As the experimenter, I want Tasks worded like real user requests with no file or function hints, so that navigation cost is part of what is measured.
18. As the experimenter, I want each Task to have Hidden Tests the agent never sees, so that the agent cannot game the grading.
19. As the experimenter, I want Hidden Tests to call only the public API, so that they grade both variants identically.
20. As the experimenter, I want every Run to start from an untouched copy of its variant, so that Runs are independent and one failure cannot poison another.
21. As the experimenter, I want three Runs per Task per variant (30 Runs total), so that agent nondeterminism is visible and averaged.
22. As the experimenter, I want the agent restricted to editing files and running the test runner and Python, so that headless Runs are safe on my machine.
23. As the experimenter, I want each Run capped at 40 turns and 15 minutes, so that a stuck agent cannot burn unbounded money.
24. As the experimenter, I want a capped Run to count as a failure with its cost still recorded, so that getting stuck shows up in the results instead of disappearing from them.
25. As the experimenter, I want a Run to pass only if its Hidden Tests pass and the visible tests still pass, so that breaking existing behavior is not rewarded.
26. As the experimenter, I want pass/fail to be binary with no partial credit, so that the headline number is simple and indisputable.
27. As the experimenter, I want cost, turns, and duration captured from the agent's own JSON output, so that I do not build any measurement tooling.
28. As the experimenter, I want one result row per Run appended to a CSV, so that raw data is inspectable and shareable.
29. As the experimenter, I want the harness to be a single script with a simple loop, so that anyone can read and rerun it in minutes.
30. As the experimenter, I want the agent invocation to be one swappable command, so that open-weight models can be plugged in later without touching the rest.
31. As the experimenter, I want to smoke-test the harness with a fake agent through that same command, so that I can verify the plumbing without spending money.
32. As the experimenter, I want the v1 agent to be Sonnet 5.5 via Claude Code headless mode, so that the headline reflects the most common daily-driver setup.
33. As the experimenter, I want one chart comparing Clean vs Messy on success rate, average cost, and average turns, so that the post has a single compelling image.
34. As the experimenter, I want a README with a results table and reproduction steps, so that readers can verify the claims.
35. As a LinkedIn reader, I want to see exactly what "messy" means, so that I can judge whether the comparison is fair.
36. As a LinkedIn reader, I want a public repo with variants, Tasks, Hidden Tests, harness, and raw CSV, so that I can reproduce or challenge the result.
37. As a LinkedIn reader, I want to see per-Task results, not just aggregates, so that I can tell whether one Task dominates the outcome.
38. As a future experimenter, I want to rerun the whole experiment with a different agent by changing one command, so that comparing open-weight models later is cheap.

## Implementation Decisions

- **Subject App**: pure-Python invoicing library, roughly 1k LOC, no external runtime dependencies. Domain: customers, line items, pricing, discounts, tax, invoice totals.
- **Variants**: two directories, Clean Variant and Messy Variant, each a self-contained copy of the Subject App with its own copy of the visible test suite.
- **Public API**: identical package name, importable functions/classes, and signatures in both variants. This is the primary test seam. The Messy Variant's flat structure must still expose the same import paths (e.g. via re-exports).
- **Derivation**: the Clean Variant is written first. The Messy Variant is produced by applying the five Degradations to the Clean Variant's internals only. Gate: the visible test suite passes unchanged on the Messy Variant, then a human reviews the diff.
- **Tasks**: five Tasks, three features and two bug fixes. Each is a plain-language request file with no hints. Bug-fix Tasks require a deliberate bug present identically in both variants, and the visible tests must not catch it.
- **Hidden Tests**: one test file per Task, stored outside both variants, copied into the Run's working copy only after the agent finishes.
- **Harness**: a single script looping over Task × variant × rep. Per Run: copy the variant to a fresh temp dir, invoke the agent with the Task text, copy in Hidden Tests, run the visible and hidden tests, append one CSV row.
- **Agent command seam**: the agent invocation is a single configurable command, the second test seam. Default: Claude Code 2.1.332 headless (`claude -p`) with JSON output, Sonnet 5.5, accept-edits permission mode, tools limited to the test runner and Python, a 40-turn cap, and a 15-minute wall-clock timeout.
- **Result row**: task, variant, rep, passed, hidden_passed, visible_passed, cost_usd, turns, duration_s, capped. Cost, turns, and duration come from the agent's JSON output. If a timeout kill leaves no JSON, record them as empty.
- **Reporting**: a small script reads the CSV and outputs one chart (success rate, average cost, average turns, Clean vs Messy) plus a per-Task table for the README.
- **Publication**: the repo is public and contains both variants, Tasks, Hidden Tests, harness, raw CSV, chart, and README.

## Testing Decisions

- Good tests here assert external behavior through the public API only, never internals. This is what lets the same tests grade two variants with different internals.
- **Visible test suite**: exercises the Subject App's public API and is identical in both variants. It must pass on both before any Run, which is the Behavioral Equivalence check.
- **Hidden Tests**: per-Task, public-API-only. Validate them before any Runs: each must fail on both untouched variants and pass on a reference solution applied to the Clean Variant.
- **Harness smoke test**: run the loop with a fake agent command, e.g. one that applies the reference solution (expect pass) and one that does nothing (expect fail). This verifies copying, test injection, grading, and CSV writing without spending money.
- No tests for the chart/report script or harness internals.
- Prior art: none. The repo is empty.

## Out of Scope

- Open-weight models (the swappable agent command is the only accommodation).
- Opus or any model other than Sonnet 5.5 in v1.
- Multiple Subject Apps or multiple languages.
- Iterative or dependent Tasks.
- Statistical significance testing, confidence intervals, or a rigorous benchmark methodology.
- LLM-judged code quality of the agent's output.
- Docker, sandboxes, CI, or any orchestration framework.
- Isolating the effect of individual Degradations.

## Further Notes

- The aim is credible and shareable, not rigorous. Prefer transparency (public raw data, visible diff of Degradations) over methodological machinery.
- Expected cost: 30 Runs at roughly $0.10–0.50 each.
- Domain vocabulary is defined in the root GLOSSARY.md. Use those terms (Subject App, Clean Variant, Messy Variant, Degradation, Behavioral Equivalence, Task, Hidden Tests, Run) throughout.
