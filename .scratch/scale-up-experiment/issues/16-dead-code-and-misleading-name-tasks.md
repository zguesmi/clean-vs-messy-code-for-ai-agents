# 16: Dead-code and misleading-name Tasks

**What to build:** One or two Tasks where a dead function that looks live, or a function with a misleading name, is the obvious place to edit. A Run that edits only that function fails the Hidden Tests, because the public API never calls it.

**Blocked by:** 15

**Status:** ready-for-agent

- [ ] Each Task names the Degradation it tests, in the task folder and not in the Task text
- [ ] Hidden Tests fail on both untouched variants and pass on the reference solutions
- [ ] A reference solution that edits only the dead or misleading function fails the Hidden Tests
- [ ] The Clean Variant has no such trap, and its reference solution is the plain edit
