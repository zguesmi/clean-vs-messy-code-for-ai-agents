"""Validate every Task on every variant with the fake agents.

The do-nothing agent leaves the variant untouched, so its Hidden Tests must fail
while its visible tests still pass. The reference agent applies the Task's
reference solution, so both suites must pass.
"""

import pytest

from runner.run import DO_NOTHING_AGENT, REFERENCE_AGENT, REPO_ROOT, all_tasks, all_variants, run_one

TASKS_DIR = REPO_ROOT / "tasks" / "small"

TASKS = [
    "01-bulk-discount",
    "02-platinum-tier",
    "03-product-code-matching",
    "04-zero-rated-discount-tax",
    "05-late-fee-after-due-date",
]
VARIANTS = ["small-clean-codebase", "small-messy-codebase"]


def _kind(variant):
    return "clean" if "clean" in variant else "messy"


CASES = [(task, variant) for task in TASKS for variant in VARIANTS]


def test_runner_finds_every_task_and_variant():
    assert all_tasks(TASKS_DIR) == TASKS
    assert all_variants(tasks_dir=TASKS_DIR) == VARIANTS


@pytest.mark.parametrize("task", TASKS)
def test_task_has_wording_hidden_tests_and_a_reference_per_variant(task):
    task_dir = TASKS_DIR / task

    assert (task_dir / "task.md").read_text().strip()
    assert list((task_dir / "hidden_tests").glob("test_*.py"))
    for variant in VARIANTS:
        assert list((task_dir / "reference" / _kind(variant)).rglob("*.py"))


@pytest.mark.parametrize("task, variant", CASES)
def test_hidden_tests_fail_on_the_untouched_variant(task, variant):
    row = run_one(task, variant, rep=1, agent_command=DO_NOTHING_AGENT, tasks_dir=TASKS_DIR)

    assert row["hidden_passed"] is False
    assert row["visible_passed"] is True
    assert row["passed"] is False


@pytest.mark.parametrize("task, variant", CASES)
def test_reference_solution_passes_hidden_and_visible_tests(task, variant):
    row = run_one(task, variant, rep=1, agent_command=REFERENCE_AGENT, tasks_dir=TASKS_DIR)

    assert row["hidden_passed"] is True
    assert row["visible_passed"] is True
    assert row["passed"] is True
