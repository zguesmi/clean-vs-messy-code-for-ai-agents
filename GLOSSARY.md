# AI Code Quality Evaluation

A small experiment measuring how codebase cleanliness affects coding-agent performance, for sharing results publicly.

## Language

**Subject App**:
The single application used in the experiment, existing in two variants.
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

**Duplicated Rule**:
One business rule that the Messy Variant holds in 3 to 4 Copies and the Clean Variant holds in one shared function.
_Avoid_: Clone group, duplicate code, repeated logic

**Copy**:
One place in the Messy Variant that holds a Duplicated Rule. Each Copy sits behind its own Entry Point.
_Avoid_: Clone, duplicate, instance

**Entry Point**:
The public function, method or property that a Hidden Test calls to reach one Copy.
_Avoid_: Endpoint, hook, seam

**Trap**:
A dead function that looks live, or a function with a misleading name, placed in the Messy Variant where an agent would edit for a Task.
_Avoid_: Decoy, honeypot, red herring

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

**Turn**:
One request from the agent to the model and its answer, inside a Run. The `turns` column is Claude Code's `num_turns` added up over the Run. The harness caps a Run at 40 Turns. Claude Code reports 41 Turns for a Run that hits the cap, because it counts the request it refused.
_Avoid_: Step, message, round
