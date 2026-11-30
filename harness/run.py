"""Run every Task on every variant, a few reps each, and append one CSV row per Run.

Usage: python3 -m harness.run [--agent-command CMD | --fake-agent NAME] [--tasks ...]
       [--variants ...] [--reps N] [--out PATH]
"""

import argparse
import csv
import os
import shlex
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
VARIANTS_DIR = REPO_ROOT / "variants"
TASKS_DIR = REPO_ROOT / "tasks"
FAKE_AGENTS_DIR = Path(__file__).resolve().parent / "fake_agents"

REFERENCE_AGENT = [sys.executable, str(FAKE_AGENTS_DIR / "apply_reference.py")]
DO_NOTHING_AGENT = [sys.executable, str(FAKE_AGENTS_DIR / "do_nothing.py")]
FAKE_AGENTS = {"reference": REFERENCE_AGENT, "do-nothing": DO_NOTHING_AGENT}

# The agent command seam. The harness runs this command in the Run's working copy,
# sends the Task text on stdin and sets EVAL_TASK and EVAL_VARIANT.
# It is None until the real agent command is set, so fake rows never reach the
# default results file by accident.
AGENT_COMMAND: list[str] | None = None

# Neutral name, so the agent cannot tell which variant it works on.
WORKDIR_NAME = "subject_app"
VISIBLE_TESTS_DIR_NAME = "tests"
HIDDEN_TESTS_DIR_NAME = "hidden_tests"
DEFAULT_RESULTS_PATH = REPO_ROOT / "results" / "results.csv"
DEFAULT_REPS = 3
COLUMNS = [
    "task", "variant", "rep", "passed", "hidden_passed", "visible_passed",
    "cost_usd", "turns", "duration_s", "capped",
]


def run_experiment(
    tasks: list[str],
    variants: list[str],
    reps: int,
    agent_command: list[str],
    results_path: Path = DEFAULT_RESULTS_PATH,
) -> None:
    for task in tasks:
        for variant in variants:
            for rep in range(1, reps + 1):
                row = run_one(task, variant, rep, agent_command)
                _append_row(results_path, row)
                print(f"{task} {variant} rep {rep}: {'passed' if row['passed'] else 'failed'}")


def run_one(task: str, variant: str, rep: int, agent_command: list[str]) -> dict:
    with tempfile.TemporaryDirectory() as tmp:
        workdir = Path(tmp) / WORKDIR_NAME
        shutil.copytree(VARIANTS_DIR / variant, workdir, ignore=_ignore_caches)
        _run_agent(agent_command, task, variant, workdir)
        _replace_dir(VARIANTS_DIR / variant / VISIBLE_TESTS_DIR_NAME, workdir / VISIBLE_TESTS_DIR_NAME)
        _replace_dir(TASKS_DIR / task / HIDDEN_TESTS_DIR_NAME, workdir / HIDDEN_TESTS_DIR_NAME)
        visible_passed = _tests_pass(workdir, VISIBLE_TESTS_DIR_NAME)
        hidden_passed = _tests_pass(workdir, HIDDEN_TESTS_DIR_NAME)
    return {
        "task": task,
        "variant": variant,
        "rep": rep,
        "passed": hidden_passed and visible_passed,
        "hidden_passed": hidden_passed,
        "visible_passed": visible_passed,
        "cost_usd": None,
        "turns": None,
        "duration_s": None,
        "capped": False,
    }


def _append_row(results_path: Path, row: dict) -> None:
    results_path.parent.mkdir(parents=True, exist_ok=True)
    write_header = not results_path.exists()
    with results_path.open("a", newline="") as file:
        writer = csv.DictWriter(file, fieldnames=COLUMNS)
        if write_header:
            writer.writeheader()
        writer.writerow({column: _csv_value(row[column]) for column in COLUMNS})


def _csv_value(value: object) -> str:
    if value is None:
        return ""
    if isinstance(value, bool):
        return "true" if value else "false"
    return str(value)


def _replace_dir(source: Path, destination: Path) -> None:
    """Copy source to destination, dropping whatever the agent left there."""
    shutil.rmtree(destination, ignore_errors=True)
    shutil.copytree(source, destination, ignore=_ignore_caches)


def _ignore_caches(_dir: str, names: list[str]) -> list[str]:
    return [name for name in names if name in ("__pycache__", ".pytest_cache")]


def _run_agent(agent_command: list[str], task: str, variant: str, workdir: Path) -> None:
    task_text = (TASKS_DIR / task / "task.md").read_text()
    env = {**os.environ, "EVAL_TASK": task, "EVAL_VARIANT": variant}
    subprocess.run(agent_command, cwd=workdir, input=task_text, text=True, env=env, check=False)


def _tests_pass(workdir: Path, test_dir: str) -> bool:
    result = subprocess.run(
        [sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider", test_dir],
        cwd=workdir,
        capture_output=True,
        text=True,
    )
    return result.returncode == 0


def all_tasks() -> list[str]:
    return _subdirectories(TASKS_DIR)


def all_variants() -> list[str]:
    return _subdirectories(VARIANTS_DIR)


def _subdirectories(directory: Path) -> list[str]:
    return sorted(path.name for path in directory.iterdir() if path.is_dir())


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    agent = parser.add_mutually_exclusive_group()
    agent.add_argument("--agent-command", help="agent command line, with absolute paths; overrides AGENT_COMMAND")
    agent.add_argument("--fake-agent", choices=FAKE_AGENTS, help="use a fake agent instead of AGENT_COMMAND")
    parser.add_argument("--tasks", nargs="+", default=all_tasks())
    parser.add_argument("--variants", nargs="+", default=all_variants())
    parser.add_argument("--reps", type=int, default=DEFAULT_REPS)
    parser.add_argument("--out", type=Path, default=DEFAULT_RESULTS_PATH)
    args = parser.parse_args()
    if args.agent_command:
        agent_command = shlex.split(args.agent_command)
    elif args.fake_agent:
        agent_command = FAKE_AGENTS[args.fake_agent]
    elif AGENT_COMMAND:
        agent_command = AGENT_COMMAND
    else:
        parser.error("AGENT_COMMAND is not set; pass --agent-command or --fake-agent")
    run_experiment(args.tasks, args.variants, args.reps, agent_command, args.out)


if __name__ == "__main__":
    main()
