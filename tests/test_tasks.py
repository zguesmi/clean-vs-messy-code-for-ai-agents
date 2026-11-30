"""Validate every Task on every variant with the fake agents.

The do-nothing agent leaves the variant untouched, so its Hidden Tests must fail
while its visible tests still pass. The reference agent applies the Task's
reference solution, so both suites must pass.
"""

import pytest

from harness.run import DO_NOTHING_AGENT, REFERENCE_AGENT, TASKS_DIR, all_tasks, all_variants, run_one

TASKS = [
    "01-bulk-discount",
    "02-platinum-tier",
    "03-product-code-matching",
    "04-zero-rated-discount-tax",
    "05-late-fee-after-due-date",
]
VARIANTS = ["clean", "messy"]
CASES = [(task, variant) for task in TASKS for variant in VARIANTS]


def test_harness_finds_every_task_and_variant():
    assert all_tasks() == TASKS
    assert all_variants() == VARIANTS


@pytest.mark.parametrize("task", TASKS)
def test_task_has_wording_hidden_tests_and_a_reference_per_variant(task):
    task_dir = TASKS_DIR / task

    assert (task_dir / "task.md").read_text().strip()
    assert list((task_dir / "hidden_tests").glob("test_*.py"))
    for variant in VARIANTS:
        assert list((task_dir / "reference" / variant).rglob("*.py"))


@pytest.mark.parametrize("task, variant", CASES)
def test_hidden_tests_fail_on_the_untouched_variant(task, variant):
    row = run_one(task, variant, rep=1, agent_command=DO_NOTHING_AGENT)

    assert row["hidden_passed"] is False
    assert row["visible_passed"] is True
    assert row["passed"] is False


@pytest.mark.parametrize("task, variant", CASES)
def test_reference_solution_passes_hidden_and_visible_tests(task, variant):
    row = run_one(task, variant, rep=1, agent_command=REFERENCE_AGENT)

    assert row["hidden_passed"] is True
    assert row["visible_passed"] is True
    assert row["passed"] is True
