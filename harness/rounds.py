"""Run the experiment in rounds of one rep per Task and variant, until every pair has --reps rows.

Usage: python3 -m harness.rounds --reps N [--out PATH] [--diffs-dir PATH]
       [--variants-dir PATH] [--tasks-dir PATH] [--tasks ...] [--variants ...]
       [--agent-command CMD | --fake-agent NAME]
"""

import argparse
import csv
import os
import re
import shlex
import signal
import subprocess
import sys
import tempfile
from pathlib import Path

from harness.run import (
    AGENT_COMMAND, DEFAULT_RESULTS_PATH, DIFFS_DIR_NAME, FAKE_AGENTS, TASKS_DIR, VARIANTS_DIR,
    all_tasks, all_variants,
)

REPO_ROOT = Path(__file__).resolve().parent.parent
POLL_SECONDS = 15
QUOTA_STOP_STATUS = 3
HARNESS_FAILED_STATUS = 1
STOP_GRACE_SECONDS = 10

# A log line that matches this means the agent hit the subscription quota or a
# rate limit. "agent exited with code" is not on the list: the harness prints it
# for any failing agent, with the tail of the agent output, so a quota failure
# still matches through that tail.
QUOTA_PATTERN = re.compile(r"usage limit|usage_limit|rate limit|rate_limit|quota|overloaded|limit reached", re.IGNORECASE)
# A Run with this many turns or fewer did no real work.
MAX_FAILED_TURNS = 2


def run_rounds(
    reps: int,
    agent_command: list[str],
    results_path: Path = DEFAULT_RESULTS_PATH,
    diffs_dir: Path | None = None,
    variants_dir: Path = VARIANTS_DIR,
    tasks_dir: Path = TASKS_DIR,
    tasks: list[str] | None = None,
    variants: list[str] | None = None,
    poll_seconds: float = POLL_SECONDS,
) -> int:
    """Run rounds until every pair has reps rows. Return 0 when done.

    Return HARNESS_FAILED_STATUS when a harness process fails for a reason
    that is not the quota, for example an unknown Task.

    Each Run is its own harness process. When a Run hits the quota, the runner
    stops it, removes its row and diff, and returns QUOTA_STOP_STATUS. A second
    call after the quota resets continues from the rows in the results file.
    """
    diffs_dir = diffs_dir or results_path.parent / DIFFS_DIR_NAME
    pairs = [(task, variant) for task in tasks or all_tasks(tasks_dir) for variant in variants or all_variants(variants_dir)]
    for round_number in range(1, reps + 1):
        for task, variant in pairs:
            if _rep_count(results_path, task, variant) >= round_number:
                continue
            rows_before = len(_read_rows(results_path))
            log_hit_quota, harness_status = _run_pair(
                task, variant, agent_command, results_path, diffs_dir, variants_dir, tasks_dir, poll_seconds,
            )
            new_rows = _read_rows(results_path)[rows_before:]
            failed = [row for row in new_rows if log_hit_quota or _is_failed_run(row)]
            if log_hit_quota or failed:
                _remove_rows(results_path, diffs_dir, failed)
                print(f"Stopped: {task} {variant} looks like a quota or rate-limit failure."
                      f" Removed {len(failed)} row(s). Run the same command again after the quota resets.",
                      file=sys.stderr)
                return QUOTA_STOP_STATUS
            if harness_status != 0:
                print(f"Stopped: the harness failed on {task} {variant} with exit code {harness_status}.",
                      file=sys.stderr)
                return HARNESS_FAILED_STATUS
    return 0


def _is_failed_run(row: dict) -> bool:
    """A Run the agent never really started: no cost or almost no turns, and not stopped by a cap.

    A Run killed at the time cap has no cost either, but it is a real result, so it stays.
    """
    if row["capped"] == "true":
        return False
    turns = row["turns"].strip()
    return not row["cost_usd"].strip() or not turns or float(turns) <= MAX_FAILED_TURNS


def _remove_rows(results_path: Path, diffs_dir: Path, removed: list[dict]) -> None:
    """Rewrite the results file without the removed rows, then delete their diffs."""
    if not removed:
        return
    with results_path.open(newline="") as file:
        reader = csv.DictReader(file)
        header = reader.fieldnames
        rows = [row for row in reader if row not in removed]
    new_path = results_path.with_name(results_path.name + ".new")
    with new_path.open("w", newline="") as file:
        writer = csv.DictWriter(file, fieldnames=header)
        writer.writeheader()
        writer.writerows(rows)
    os.replace(new_path, results_path)
    for row in removed:
        (diffs_dir / row["task"] / f"{row['variant']}-rep{row['rep']}.diff").unlink(missing_ok=True)


def _rep_count(results_path: Path, task: str, variant: str) -> int:
    return sum(1 for row in _read_rows(results_path) if row["task"] == task and row["variant"] == variant)


def _read_rows(results_path: Path) -> list[dict]:
    if not results_path.exists():
        return []
    with results_path.open(newline="") as file:
        return list(csv.DictReader(file))


def _run_pair(task, variant, agent_command, results_path, diffs_dir, variants_dir, tasks_dir, poll_seconds) -> tuple[bool, int]:
    """Run one rep of one pair in its own process group.

    Return whether its log shows a quota error, and the harness exit code.

    The log is checked every poll_seconds, so a Run stuck on rate-limit retries
    is killed before the harness records it.
    """
    command = [
        sys.executable, "-m", "harness.run", "--reps", "1",
        "--agent-command", shlex.join(agent_command),
        "--tasks", task, "--variants", variant,
        "--out", str(results_path), "--diffs-dir", str(diffs_dir),
        "--variants-dir", str(variants_dir), "--tasks-dir", str(tasks_dir),
    ]
    with tempfile.TemporaryDirectory() as tmp:
        # The harness writes the log through its own file handle and the runner
        # reads it through another, so the reads never move the harness's write position.
        log_path = Path(tmp) / "run.log"
        with log_path.open("w") as log:
            process = subprocess.Popen(
                command, cwd=REPO_ROOT, stdout=log, stderr=subprocess.STDOUT, start_new_session=True,
            )
        try:
            while not _finished_within(process, poll_seconds) and not _log_hit_quota(log_path):
                pass
        finally:
            _stop(process)
        log_text = log_path.read_text(errors="replace")
    sys.stdout.write(log_text)
    return _log_hit_quota_text(log_text), process.returncode


def _finished_within(process: subprocess.Popen, seconds: float) -> bool:
    try:
        process.wait(timeout=seconds)
    except subprocess.TimeoutExpired:
        return False
    return True


def _log_hit_quota(log_path: Path) -> bool:
    return _log_hit_quota_text(log_path.read_text(errors="replace"))


def _log_hit_quota_text(log_text: str) -> bool:
    return any(QUOTA_PATTERN.search(line) for line in log_text.splitlines())


def _stop(process: subprocess.Popen) -> None:
    """Stop a harness process that is still running, and its agent.

    SIGTERM first, so the harness kills the agent's own process group. SIGKILL
    to the harness group if it does not exit in STOP_GRACE_SECONDS.
    """
    if process.poll() is not None:
        return
    _signal_group(process.pid, signal.SIGTERM)
    try:
        process.wait(timeout=STOP_GRACE_SECONDS)
    except subprocess.TimeoutExpired:
        _signal_group(process.pid, signal.SIGKILL)
        process.wait()


def _signal_group(group_id: int, signal_number: int) -> None:
    try:
        os.killpg(group_id, signal_number)
    except ProcessLookupError:
        pass


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    agent = parser.add_mutually_exclusive_group()
    agent.add_argument("--agent-command", help="agent command line, with absolute paths; overrides AGENT_COMMAND")
    agent.add_argument("--fake-agent", choices=FAKE_AGENTS, help="use a fake agent instead of AGENT_COMMAND")
    parser.add_argument("--reps", type=int, required=True, help="reps every Task and variant pair should reach")
    parser.add_argument("--out", type=Path, default=DEFAULT_RESULTS_PATH)
    parser.add_argument("--diffs-dir", type=Path, help='where to save each Run diff; default: a "diffs" folder next to --out')
    parser.add_argument("--variants-dir", type=Path, default=VARIANTS_DIR, help="folder of variants; default: variants/")
    parser.add_argument("--tasks-dir", type=Path, default=TASKS_DIR, help="folder of Tasks; default: tasks/")
    parser.add_argument("--tasks", nargs="+", help="Task names; default: every folder in --tasks-dir")
    parser.add_argument("--variants", nargs="+", help="variant names; default: every folder in --variants-dir")
    args = parser.parse_args()
    if args.agent_command:
        agent_command = shlex.split(args.agent_command)
    elif args.fake_agent:
        agent_command = FAKE_AGENTS[args.fake_agent]
    else:
        agent_command = AGENT_COMMAND
    sys.exit(run_rounds(
        args.reps, agent_command, args.out, args.diffs_dir, args.variants_dir, args.tasks_dir,
        args.tasks, args.variants,
    ))


if __name__ == "__main__":
    main()
