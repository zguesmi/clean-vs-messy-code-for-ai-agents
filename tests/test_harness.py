import sys
from pathlib import Path

import pytest

from harness.run import DO_NOTHING_AGENT, REFERENCE_AGENT, VARIANTS_DIR, run_one

TASK = "01-bulk-discount"
VARIANTS = ["clean", "messy"]


@pytest.mark.parametrize("variant", VARIANTS)
def test_run_with_reference_solution_agent_passes(variant):
    row = run_one(TASK, variant, rep=1, agent_command=REFERENCE_AGENT)

    assert row["passed"] is True
    assert row["hidden_passed"] is True
    assert row["visible_passed"] is True


@pytest.mark.parametrize("variant", VARIANTS)
def test_run_with_do_nothing_agent_fails_on_hidden_tests_only(variant):
    row = run_one(TASK, variant, rep=1, agent_command=DO_NOTHING_AGENT)

    assert row["passed"] is False
    assert row["hidden_passed"] is False
    assert row["visible_passed"] is True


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

    row = run_one(TASK, "clean", rep=1, agent_command=regressing_agent)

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

    run_one(TASK, "clean", rep=1, agent_command=listing_agent)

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
    before = _snapshot(VARIANTS_DIR / "clean")

    run_one(TASK, "clean", rep=1, agent_command=REFERENCE_AGENT)

    assert _snapshot(VARIANTS_DIR / "clean") == before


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

    row = run_one(TASK, "clean", rep=1, agent_command=test_deleting_agent)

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

    row = run_one(TASK, "clean", rep=1, agent_command=folder_making_agent)

    assert row["hidden_passed"] is False
