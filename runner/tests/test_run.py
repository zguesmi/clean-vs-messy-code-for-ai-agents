import sys
from pathlib import Path

from functools import partial

from runner.run import DO_NOTHING_AGENT, REFERENCE_AGENT, REPO_ROOT, VARIANTS_DIR, run_one as _run_one

SMALL_TASKS_DIR = REPO_ROOT / "tasks" / "small"
run_one = partial(_run_one, tasks_dir=SMALL_TASKS_DIR)

TASK = "01-bulk-discount"


def _agent_from_source(tmp_path: Path, source: str) -> list[str]:
    script = tmp_path / "agent.py"
    script.write_text(source)
    return [sys.executable, str(script)]


def test_run_fails_when_agent_breaks_visible_tests(tmp_path):
    regressing_agent = _agent_from_source(
        tmp_path,
        f"""
import subprocess, pathlib
subprocess.run({REFERENCE_AGENT!r}, check=True)
path = pathlib.Path("invoicing/line_item.py")
source = path.read_text()
assert "self.quantity <= 0" in source
path.write_text(source.replace("self.quantity <= 0", "False"))
""",
    )

    row = run_one(TASK, "small-clean-codebase", rep=1, agent_command=regressing_agent)

    assert row["hidden_passed"] is True
    assert row["visible_passed"] is False
    assert row["passed"] is False


def test_agent_cannot_see_hidden_tests(tmp_path):
    seen_files = tmp_path / "seen.txt"
    listing_agent = _agent_from_source(
        tmp_path,
        f"""
import pathlib
names = [path.name for path in pathlib.Path.cwd().rglob("*")]
pathlib.Path({str(seen_files)!r}).write_text("\\n".join(names))
""",
    )

    run_one(TASK, "small-clean-codebase", rep=1, agent_command=listing_agent)

    seen = seen_files.read_text().splitlines()
    assert "test_invoice.py" in seen
    assert "test_bulk_discount.py" not in seen


def _snapshot(directory: Path) -> dict[str, bytes]:
    return {
        str(path.relative_to(directory)): path.read_bytes()
        for path in directory.rglob("*")
        if path.is_file() and "__pycache__" not in path.parts
    }


def test_run_leaves_original_variant_untouched():
    before = _snapshot(VARIANTS_DIR / "small-clean-codebase")

    run_one(TASK, "small-clean-codebase", rep=1, agent_command=REFERENCE_AGENT)

    assert _snapshot(VARIANTS_DIR / "small-clean-codebase") == before


def test_visible_tests_are_graded_from_the_original_variant(tmp_path):
    test_deleting_agent = _agent_from_source(
        tmp_path,
        """
import pathlib
for test_file in pathlib.Path("tests").glob("test_*.py"):
    test_file.write_text("def test_nothing():\\n    pass\\n")
pathlib.Path("invoicing/__init__.py").write_text("")
""",
    )

    row = run_one(TASK, "small-clean-codebase", rep=1, agent_command=test_deleting_agent)

    assert row["visible_passed"] is False


def test_hidden_tests_replace_a_folder_of_the_same_name_made_by_the_agent(tmp_path):
    folder_making_agent = _agent_from_source(
        tmp_path,
        """
import pathlib
pathlib.Path("hidden_tests").mkdir()
pathlib.Path("hidden_tests/test_fake.py").write_text("def test_nothing():\\n    pass\\n")
""",
    )

    row = run_one(TASK, "small-clean-codebase", rep=1, agent_command=folder_making_agent)

    assert row["hidden_passed"] is False


def test_diff_counts_the_agent_changes_but_not_hidden_tests_or_caches(tmp_path):
    one_line_agent = _agent_from_source(
        tmp_path,
        """
import pathlib
path = pathlib.Path("invoicing/line_item.py")
source = path.read_text()
assert "self.quantity <= 0" in source
path.write_text(source.replace("self.quantity <= 0", "self.quantity < 1", 1))
pathlib.Path("invoicing/__pycache__").mkdir(exist_ok=True)
pathlib.Path("invoicing/__pycache__/junk.pyc").write_bytes(b"junk")
pathlib.Path(".pytest_cache").mkdir(exist_ok=True)
pathlib.Path(".pytest_cache/junk").write_text("junk")
""",
    )

    row = run_one(TASK, "small-clean-codebase", rep=1, agent_command=one_line_agent)

    assert (row["files_changed"], row["lines_added"], row["lines_removed"]) == (1, 1, 1)
    assert "invoicing/line_item.py" in row["diff"]
    assert "+" in row["diff"] and "self.quantity < 1" in row["diff"]
    assert "hidden_tests" not in row["diff"]
    assert "junk" not in row["diff"]


def test_diff_counts_added_and_deleted_files(tmp_path):
    file_agent = _agent_from_source(
        tmp_path,
        """
import pathlib
pathlib.Path("invoicing/notes.py").write_text("A = 1\\nB = 2\\n")
pathlib.Path("invoicing/errors.py").unlink()
""",
    )
    removed_lines = len((VARIANTS_DIR / "small-clean-codebase" / "invoicing" / "errors.py").read_text().splitlines())

    row = run_one(TASK, "small-clean-codebase", rep=1, agent_command=file_agent)

    assert (row["files_changed"], row["lines_added"], row["lines_removed"]) == (2, 2, removed_lines)


def test_reference_agent_gives_a_diff_and_do_nothing_agent_gives_none():
    reference_row = run_one(TASK, "small-clean-codebase", rep=1, agent_command=REFERENCE_AGENT)
    idle_row = run_one(TASK, "small-clean-codebase", rep=1, agent_command=DO_NOTHING_AGENT)

    assert reference_row["files_changed"] > 0
    assert reference_row["lines_added"] > 0
    assert reference_row["diff"].startswith("--- a/")
    assert (idle_row["files_changed"], idle_row["lines_added"], idle_row["lines_removed"]) == (0, 0, 0)
    assert idle_row["diff"] == ""


def test_diff_splits_lines_only_on_newline_and_marks_a_missing_final_newline(tmp_path):
    agent = _agent_from_source(
        tmp_path,
        """
import pathlib
pathlib.Path("invoicing/notes.py").write_text("A = '\\u2028x'\\r\\nB = 2", newline="")
""",
    )

    row = run_one(TASK, "small-clean-codebase", rep=1, agent_command=agent)

    assert (row["files_changed"], row["lines_added"], row["lines_removed"]) == (1, 2, 0)
    assert row["diff"].endswith("+B = 2\n\\ No newline at end of file\n")
