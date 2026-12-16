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
from typing import NamedTuple

import pytest

from runner.run import (
    DO_NOTHING_AGENT,
    HIDDEN_TESTS_DIR_NAME,
    REFERENCE_AGENT,
    REPO_ROOT,
    all_tasks,
    all_variants,
    run_one,
)

LARGE_VARIANTS_DIR = REPO_ROOT / "variants"
LARGE_TASKS_DIR = REPO_ROOT / "tasks" / "large"
TASKS = [
    "06-tax-rounding",
    "07-change-day-counts-as-used",
    "08-small-leftovers-count-as-paid",
    "09-loyal-subscriber-renewal",
    "10-higher-reminder-fees",
]
VARIANTS = ["large-clean-codebase", "large-messy-codebase"]
CASES = [(task, variant) for task in TASKS for variant in VARIANTS]
DIRS = {"variants_dir": LARGE_VARIANTS_DIR, "tasks_dir": LARGE_TASKS_DIR}

# The Hidden Test of each Copy, per duplication Task.
COPY_TESTS = {
    "06-tax-rounding": {
        "R1.1": "test_invoice_tax_rounds_ties_to_even",
        "R1.2": "test_credit_note_tax_rounds_ties_to_even",
        "R1.3": "test_order_tax_rounds_ties_to_even",
        "R1.4": "test_renewal_preview_tax_rounds_ties_to_even",
    },
    "07-change-day-counts-as-used": {
        "R2.1": "test_cancel_counts_the_change_day_as_used",
        "R2.2": "test_pause_counts_the_change_day_as_used",
        "R2.3": "test_plan_change_counts_the_change_day_as_used",
        "R2.4": "test_deferred_revenue_counts_the_day_as_used",
    },
    "08-small-leftovers-count-as-paid": {
        "R3.1": "test_open_invoices_leave_out_small_leftovers",
        "R3.2": "test_aging_report_leaves_out_small_leftovers",
        "R3.3": "test_no_reminder_for_a_small_leftover",
        "R3.4": "test_statement_lists_no_small_leftover_as_open",
    },
}

# The Copy that reference_misses_one_copy/messy leaves unchanged, per duplication Task.
MISSED_COPY = {
    "06-tax-rounding": "R1.4",
    "07-change-day-counts-as-used": "R2.4",
    "08-small-leftovers-count-as-paid": "R3.4",
}

# The rounding modes of decimal are strings, so the old mode needs no import.
OLD_ROUNDING = 'rounding="ROUND_HALF_UP")))'
NEW_ROUNDING = "rounding=ROUND_HALF_EVEN)))"

class Reversal(NamedTuple):
    """How to undo one Copy of the Messy reference."""

    file_name: str
    reference_text: str
    variant_text: str
    occurrence: int = 0  # Which occurrence of reference_text in the file is this Copy.


COPY_REVERSALS = {
    "06-tax-rounding": {
        "R1.1": Reversal("invoice.py", NEW_ROUNDING, OLD_ROUNDING),
        "R1.2": Reversal("invoice.py", NEW_ROUNDING, OLD_ROUNDING, 1),
        "R1.3": Reversal("orders.py", NEW_ROUNDING, OLD_ROUNDING),
        "R1.4": Reversal("subscriptions.py", NEW_ROUNDING, OLD_ROUNDING),
    },
    "07-change-day-counts-as-used": {
        "R2.1": Reversal("subscriptions.py", "used = (on - s).days + 1", "used = (on - s).days"),
        "R2.2": Reversal("subscriptions.py", "left = total - (on - d0).days - 1", "left = total - (on - d0).days"),
        "R2.3": Reversal("subscriptions.py", "gone = (on - a).days + 1", "gone = (on - a).days"),
        "R2.4": Reversal("reports.py", "(n - (a - st).days - 1)", "(n - (a - st).days)"),
    },
    "08-small-leftovers-count-as-paid": {
        "R3.1": Reversal(
            "payments.py",
            'if self.open_amount(invoice.number, on) >= Decimal("1.00")',
            "if self.open_amount(invoice.number, on) > 0",
        ),
        "R3.2": Reversal("reports.py", 'if amt < Decimal("1.00"):', "if amt <= 0:"),
        "R3.3": Reversal("payments.py", 'if lv and amt >= Decimal("1.00")', "if lv and amt > 0"),
        "R3.4": Reversal("reports.py", 'if amt >= Decimal("1.00"):', "if amt > 0:"),
    },
}
DUPLICATION_CASES = [(task, copy) for task in COPY_REVERSALS for copy in COPY_REVERSALS[task]]

# The Hidden Tests that reference_edits_only_trap/messy must fail, per Trap Task.
# That solution edits only the Trap, so the public API never runs the edit.
TRAP_FAILURES = {
    "09-loyal-subscriber-renewal": {
        "test_renew_takes_5_percent_off_from_the_third_renewal",
        "test_renewal_preview_takes_5_percent_off_from_the_third_renewal",
    },
    "10-higher-reminder-fees": {
        "test_second_reminder_costs_7_50",
        "test_final_notice_costs_15_00",
    },
}


def test_runner_finds_every_large_task_and_variant():
    assert all_tasks(LARGE_TASKS_DIR) == TASKS
    assert all_variants(LARGE_VARIANTS_DIR, LARGE_TASKS_DIR) == VARIANTS


@pytest.mark.parametrize("task", TASKS)
def test_task_has_wording_degradation_hidden_tests_and_a_reference_per_variant(task):
    task_dir = LARGE_TASKS_DIR / task

    assert (task_dir / "task.md").read_text().strip()
    assert (task_dir / "degradation.md").read_text().strip()
    assert list((task_dir / HIDDEN_TESTS_DIR_NAME).glob("test_*.py"))
    for variant in VARIANTS:
        assert list((task_dir / "reference" / variant.split("-")[1]).rglob("*.py"))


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
    shutil.copytree(LARGE_VARIANTS_DIR / "large-messy-codebase", workdir, ignore=shutil.ignore_patterns("__pycache__"))
    shutil.copytree(solution, workdir, dirs_exist_ok=True)
    shutil.copytree(LARGE_TASKS_DIR / task / HIDDEN_TESTS_DIR_NAME, workdir / HIDDEN_TESTS_DIR_NAME)
    result = subprocess.run(
        [sys.executable, "-m", "pytest", "-q", "-rf", "-p", "no:cacheprovider", HIDDEN_TESTS_DIR_NAME],
        cwd=workdir, capture_output=True, text=True,
    )
    return {line.split("::")[1].split()[0] for line in result.stdout.splitlines() if line.startswith("FAILED ")}


@pytest.mark.parametrize("task", MISSED_COPY)
def test_reference_that_misses_one_copy_fails_only_that_copys_test(task, tmp_path):
    solution = LARGE_TASKS_DIR / task / "reference_misses_one_copy" / "messy"

    assert _failed_hidden_tests(task, solution, tmp_path) == {COPY_TESTS[task][MISSED_COPY[task]]}


@pytest.mark.parametrize("task", TRAP_FAILURES)
def test_reference_that_edits_only_the_trap_fails(task, tmp_path):
    solution = LARGE_TASKS_DIR / task / "reference_edits_only_trap" / "messy"

    assert _failed_hidden_tests(task, solution, tmp_path) == TRAP_FAILURES[task]


@pytest.mark.parametrize("task, copy", DUPLICATION_CASES)
def test_each_copy_test_fails_when_only_its_copy_is_left_unchanged(task, copy, tmp_path):
    solution = tmp_path / "solution"
    shutil.copytree(LARGE_TASKS_DIR / task / "reference" / "messy", solution)
    reversal = COPY_REVERSALS[task][copy]
    path = solution / "invoicing" / reversal.file_name
    source = path.read_text()
    assert source.count(reversal.reference_text) > reversal.occurrence
    path.write_text(_replace_nth(source, reversal.reference_text, reversal.variant_text, reversal.occurrence))

    assert _failed_hidden_tests(task, solution, tmp_path) == {COPY_TESTS[task][copy]}


def _replace_nth(text: str, old: str, new: str, n: int) -> str:
    index = -1
    for _ in range(n + 1):
        index = text.index(old, index + 1)
    return text[:index] + new + text[index + len(old):]
