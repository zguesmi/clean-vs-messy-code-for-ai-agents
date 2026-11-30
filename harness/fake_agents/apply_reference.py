"""Fake agent that copies the Task's reference solution into the working copy.

The harness runs it in the Run's working copy and sets EVAL_TASK and EVAL_VARIANT.
"""

import os
import shutil
import sys
from pathlib import Path

TASKS_DIR = Path(__file__).resolve().parents[2] / "tasks"


def main() -> None:
    sys.stdin.read()
    reference = TASKS_DIR / os.environ["EVAL_TASK"] / "reference" / os.environ["EVAL_VARIANT"]
    shutil.copytree(reference, Path.cwd(), dirs_exist_ok=True)


if __name__ == "__main__":
    main()
