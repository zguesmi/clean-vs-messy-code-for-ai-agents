# 14: Large Messy Variant

**What to build:** The Messy Variant derived from the large Clean Variant. It has the five Degradations from `docs/degradations.md`, the 3 to 4 copies of each logic block from the ticket 12 Degradation map, and the dead functions that look live. The public API and the visible test suite are the same as in the Clean Variant.

**Blocked by:** 13

**Status:** ready-for-agent

- [ ] The visible test suite is a byte-identical copy and passes, which proves Behavioral Equivalence
- [ ] Each duplicated copy is reachable through the public entry point that ticket 12 names
- [ ] No dead function is reachable from the public API
- [ ] No misleading comments, as in the first Messy Variant
- [ ] `docs/degradations.md` lists every copy and every dead function by name
- [ ] A human reviews the Clean-to-Messy diff
