"""Validate the large-app Tasks on both large variants.

The do-nothing agent leaves the variant untouched, so the Hidden Tests must fail
while the visible tests pass. The reference agent applies the Task's reference
solution, so both suites must pass. For a duplication Task, a solution that
misses one Copy must fail exactly the Hidden Test of that Copy.
"""

import shutil
import subprocess
import sys
from pathlib import Path

import pytest

from harness.run import (
    DO_NOTHING_AGENT,
    HIDDEN_TESTS_DIR_NAME,
    REFERENCE_AGENT,
    REPO_ROOT,
    all_tasks,
    all_variants,
    run_one,
)

LARGE_VARIANTS_DIR = REPO_ROOT / "variants-large"
LARGE_TASKS_DIR = REPO_ROOT / "tasks-large"
TASKS = ["06-tax-rounding"]
VARIANTS = ["clean", "messy"]
CASES = [(task, variant) for task in TASKS for variant in VARIANTS]
DIRS = {"variants_dir": LARGE_VARIANTS_DIR, "tasks_dir": LARGE_TASKS_DIR}

TAX_TESTS = {
    "R1.1": "test_invoice_tax_rounds_ties_to_even",
    "R1.2": "test_credit_note_tax_rounds_ties_to_even",
    "R1.3": "test_order_tax_rounds_ties_to_even",
    "R1.4": "test_renewal_preview_tax_rounds_ties_to_even",
}


def test_harness_finds_every_large_task_and_variant():
    assert all_tasks(LARGE_TASKS_DIR) == TASKS
    assert all_variants(LARGE_VARIANTS_DIR) == VARIANTS


@pytest.mark.parametrize("task", TASKS)
def test_task_has_wording_degradation_hidden_tests_and_a_reference_per_variant(task):
    task_dir = LARGE_TASKS_DIR / task

    assert (task_dir / "task.md").read_text().strip()
    assert (task_dir / "degradation.md").read_text().strip()
    assert list((task_dir / HIDDEN_TESTS_DIR_NAME).glob("test_*.py"))
    for variant in VARIANTS:
        assert list((task_dir / "reference" / variant).rglob("*.py"))


@pytest.mark.parametrize("task, variant", CASES)
def test_hidden_tests_fail_on_the_untouched_variant(task, variant):
    row = run_one(task, variant, rep=1, agent_command=DO_NOTHING_AGENT, **DIRS)

    assert row["hidden_passed"] is False
    assert row["visible_passed"] is True
    assert row["passed"] is False


@pytest.mark.parametrize("task, variant", CASES)
def test_reference_solution_passes_hidden_and_visible_tests(task, variant):
    row = run_one(task, variant, rep=1, agent_command=REFERENCE_AGENT, **DIRS)

    assert row["hidden_passed"] is True
    assert row["visible_passed"] is True
    assert row["passed"] is True


def _failed_hidden_tests(task: str, solution: Path, tmp_path: Path) -> set[str]:
    """Copy the Messy Variant, apply the solution files, run the Hidden Tests, return the failed test names."""
    workdir = tmp_path / "work"
    shutil.copytree(LARGE_VARIANTS_DIR / "messy", workdir, ignore=shutil.ignore_patterns("__pycache__"))
    shutil.copytree(solution, workdir, dirs_exist_ok=True)
    shutil.copytree(LARGE_TASKS_DIR / task / HIDDEN_TESTS_DIR_NAME, workdir / HIDDEN_TESTS_DIR_NAME)
    result = subprocess.run(
        [sys.executable, "-m", "pytest", "-q", "-rf", "-p", "no:cacheprovider", HIDDEN_TESTS_DIR_NAME],
        cwd=workdir, capture_output=True, text=True,
    )
    return {line.split("::")[1].split()[0] for line in result.stdout.splitlines() if line.startswith("FAILED ")}


def test_reference_that_misses_one_tax_copy_fails_only_that_copys_test(tmp_path):
    solution = LARGE_TASKS_DIR / "06-tax-rounding" / "reference_misses_one_copy" / "messy"

    assert _failed_hidden_tests("06-tax-rounding", solution, tmp_path) == {TAX_TESTS["R1.4"]}


# The messy reference changes one rounding call per Copy. Each entry names the
# file of a Copy and which occurrence of the changed call in that file it is.
TAX_COPY_PLACES = {"R1.1": ("invoice.py", 0), "R1.2": ("invoice.py", 1), "R1.3": ("orders.py", 0), "R1.4": ("subscriptions.py", 0)}
# The rounding modes of decimal are strings, so the old mode needs no import.
OLD_ROUNDING = 'rounding="ROUND_HALF_UP")))'
NEW_ROUNDING = "rounding=ROUND_HALF_EVEN)))"


@pytest.mark.parametrize("copy", TAX_COPY_PLACES)
def test_each_tax_test_fails_when_only_its_copy_is_left_unchanged(copy, tmp_path):
    reference = LARGE_TASKS_DIR / "06-tax-rounding" / "reference" / "messy"
    solution = tmp_path / "solution"
    shutil.copytree(reference, solution)
    file_name, occurrence = TAX_COPY_PLACES[copy]
    path = solution / "invoicing" / file_name
    source = path.read_text()
    assert source.count(NEW_ROUNDING) == {"invoice.py": 2}.get(file_name, 1)
    path.write_text(_replace_nth(source, NEW_ROUNDING, OLD_ROUNDING, occurrence))

    assert _failed_hidden_tests("06-tax-rounding", solution, tmp_path) == {TAX_TESTS[copy]}


def _replace_nth(text: str, old: str, new: str, n: int) -> str:
    index = -1
    for _ in range(n + 1):
        index = text.index(old, index + 1)
    return text[:index] + new + text[index + len(old):]
