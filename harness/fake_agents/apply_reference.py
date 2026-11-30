"""Fake agent that copies the Task's reference solution into the working copy.

It gets only what a real agent gets: the Task text on stdin and the working copy
as its current directory. It finds the Task by its text and the variant by the
working copy's file layout, so the harness never has to tell an agent the variant.
"""

import shutil
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
TASKS_DIR = REPO_ROOT / "tasks"
VARIANTS_DIR = REPO_ROOT / "variants"
PACKAGE = "invoicing"


def main() -> None:
    task = _task_with_text(sys.stdin.read())
    variant = _variant_with_layout(Path.cwd())
    shutil.copytree(TASKS_DIR / task / "reference" / variant, Path.cwd(), dirs_exist_ok=True)


def _task_with_text(task_text: str) -> str:
    for task_dir in sorted(TASKS_DIR.iterdir()):
        if (task_dir / "task.md").read_text() == task_text:
            return task_dir.name
    sys.exit("no Task has this text")


def _variant_with_layout(workdir: Path) -> str:
    layout = _python_files(workdir / PACKAGE)
    matches = [
        variant_dir.name for variant_dir in sorted(VARIANTS_DIR.iterdir())
        if _python_files(variant_dir / PACKAGE) == layout
    ]
    if len(matches) != 1:
        sys.exit(f"the working copy matches {len(matches)} variants, not 1")
    return matches[0]


def _python_files(package: Path) -> set[str]:
    return {str(path.relative_to(package)) for path in package.rglob("*.py")}


if __name__ == "__main__":
    main()
