# 15: Duplication Task, tracer bullet

**What to build:** One Task that changes logic the Messy Variant holds in 3 to 4 copies, run end to end on the large variants. The Hidden Tests reach every copy through its own public entry point, so a Run that misses one copy fails. This proves the full path before more Tasks are written: Task text, Hidden Tests, reference solutions, harness, saved diff and report.

**Blocked by:** 09, 14

**Status:** ready-for-agent

- [ ] Task text is worded like a real user request, with no file or function hints
- [ ] Hidden Tests have one test per copy, and each test fails if only that copy is left unchanged
- [ ] Hidden Tests fail on both untouched variants and pass on the reference solution for each variant
- [ ] A reference solution that changes all but one copy fails the Hidden Tests
- [ ] The fake-agent smoke test passes on the large variants
- [ ] One real Run per variant completes, and its saved diff shows which copies the agent changed
