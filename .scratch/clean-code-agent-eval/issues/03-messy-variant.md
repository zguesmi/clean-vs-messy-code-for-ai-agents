# 03: Messy Variant

**What to build:** Derive the Messy Variant from the full Clean Variant by applying the five Degradations to internals only: bad names, god functions, duplication, dead code, and flat structure. Do not add misleading comments. The public API (package name, import paths, function/class names, signatures) must stay identical, using re-exports if the structure is flattened. Behavioral Equivalence is proven by the unchanged visible test suite passing. The harness runs both variants. A human reviews the Clean→Messy diff to confirm it reads like realistic legacy code, not sabotage.

**Blocked by:** 02

**Status:** resolved

- [x] All five Degradations are present and noticeable in the internals
- [x] No misleading comments
- [x] Public API identical to the Clean Variant
- [x] Unchanged visible test suite passes on the Messy Variant
- [x] Task 1's Hidden Tests fail on the untouched Messy Variant and pass with a reference solution applied to it
- [x] Fake-agent harness smoke test covers both variants
- [x] Short list of which Degradations were applied where, for the README
- [ ] Human has reviewed the diff and approved it as realistic (HITL)

## Comments

Implemented in `variants/small-messy-codebase/`. The list of Degradations is in `docs/degradations.md`, outside the variant so the agent never sees it. The Task 1 reference for the Messy Variant is in `tasks/small/01-bulk-discount/reference/messy/`. `runner/tests/test_run.py` runs the fake-agent smoke tests on both variants, and `tasks/tests/test_variants.py` checks that both variants have the same visible tests.

Pending: a human reviews the Clean to Messy diff and approves it as realistic. That checkbox stays open until then.
