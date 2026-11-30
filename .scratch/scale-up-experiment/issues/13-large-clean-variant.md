# 13: Large Clean Variant

**What to build:** The Clean Variant grown to the size and module map in the ticket 12 addendum. The current public API stays, so the current Tasks and Hidden Tests still apply. A visible test suite covers the new areas through the public API only.

**Blocked by:** 12

**Status:** ready-for-agent

- [ ] Line count is inside the target range from ticket 12
- [ ] Module map matches ticket 12
- [ ] Every logic block that ticket 12 marks for duplication exists once, in one shared function called by every entry point
- [ ] The visible test suite passes and calls only the public API
- [ ] The current five Hidden Tests still fail on the untouched variant
