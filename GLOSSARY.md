# AI Code Quality Evaluation

A small experiment measuring how codebase cleanliness affects coding-agent performance, for sharing results publicly.

## Language

**Subject App**:
The single small application used in the experiment, existing in two variants.
_Avoid_: Project, repo, target

**Clean Variant**:
The version of the Subject App written to clean-code standards.
_Avoid_: Good version, baseline

**Messy Variant**:
The version of the Subject App with identical behavior to the Clean Variant but degraded code quality.
_Avoid_: Dirty version, legacy version, bad code

**Degradation**:
A deliberate code-quality flaw injected into the Messy Variant: bad names, god functions, duplication, dead code, or flat structure.
_Avoid_: Sin, smell, bug

**Behavioral Equivalence**:
The property that both variants pass the same test suite, so only code quality differs between them.
_Avoid_: Parity, same functionality

## Measuring

**Task**:
One change request (feature or bug fix) given to the agent, identical for both variants.
_Avoid_: Prompt, challenge, ticket

**Hidden Tests**:
Tests for a Task that the agent never sees; passing them is what counts as success.
_Avoid_: Eval tests, grader

**Run**:
One agent attempt at one Task on one untouched copy of a variant, producing one result row. Runs never build on each other.
_Avoid_: Trial, episode, attempt
