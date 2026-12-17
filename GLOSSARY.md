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

**Tool Call**:
One use of a tool by the agent, inside a Run. Reports and charts show this number, which is Turns minus 1.
_Avoid_: Action, step

**Turn**:
One tool call of the agent, inside a Run, plus 1 for the final answer. The `turns` column is Claude Code's `num_turns` added up over the Run. In the saved streams of ticket 19, `num_turns` is the number of tool calls plus 1. The model can make several tool calls in one response, so a Run can have more Turns than model responses. The runner caps a Run with `--max-turns 40`, which limits model responses, not Turns. So a Run can report more than 41 Turns without hitting the cap. The 08 Messy rep 2 Run reports 55 Turns from 15 model responses. A Run that hits the cap has the subtype `error_max_turns`, and the runner marks it capped.
_Avoid_: Step, message, round
