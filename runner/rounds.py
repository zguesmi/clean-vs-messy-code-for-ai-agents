"""Run the experiment in rounds of one Run per Task and variant, until each has --reps Runs.

Usage: python3 -m runner.rounds --reps N [--out PATH] [--diffs-dir PATH]
       [--variants-dir PATH] [--tasks-dir PATH] [--tasks ...] [--variants ...]
       [--agent-command CMD | --fake-agent NAME]

Exit code 0 means every Task and variant has N Runs. Exit code 3 means a Run
hit the subscription quota or a rate limit, or its saved stream shows a quota
sign or has no assistant event. The round runner then removed that Run's
row and diff, so the same command continues after the quota resets.
Exit code 1 means the Run process failed for another reason.
"""

import argparse
import csv
import json
import os
import re
import shlex
import signal
import subprocess
import sys
import tempfile
from pathlib import Path

from runner.run import (
    DEFAULT_RESULTS_PATH, DIFFS_DIR_NAME, TASKS_DIR, VARIANTS_DIR,
    add_experiment_arguments, agent_command_from, all_tasks, all_variants, diff_path, exit_on_sigterm,
    kill_process_group, stream_path,
)

REPO_ROOT = Path(__file__).resolve().parent.parent
POLL_SECONDS = 15
QUOTA_STOP_STATUS = 3
RUN_FAILED_STATUS = 1
STOP_GRACE_SECONDS = 10

# A log line that matches this pattern is a sign of the subscription quota or a
# rate limit. The pattern leaves out "agent exited with code", because the
# Run process prints that line for any failing agent. The Run process adds the tail of
# the agent output to that line, so a quota failure still matches the pattern.
QUOTA_PATTERN = re.compile(r"usage limit|usage_limit|rate limit|rate_limit|quota|overloaded|limit reached", re.IGNORECASE)
# The subset of QUOTA_PATTERN that means the quota is gone. On these signs the
# round runner stops a Run at once. On the other signs the agent may retry and
# finish, so the round runner lets the Run end and stops after it.
QUOTA_GONE_PATTERN = re.compile(r"usage limit|usage_limit|quota|limit reached", re.IGNORECASE)
# The signs of the quota in a saved stream. The stream of a normal Run has
# rate_limit_event lines with status "allowed", so QUOTA_PATTERN would match it.
# The agent can also exit with code 0 after a quota failure, so the log has no sign.
STREAM_QUOTA_PATTERN = re.compile(r"usage_limit_reached|usage limit|limit reached|hit your [\w -]{0,20}limit", re.IGNORECASE)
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
    """Run rounds until each Task and variant has reps rows, and return an exit code.

    Each round gives one more Run to every Task and variant with fewer rows than
    the round number. So after a stop, every Task and variant has the same
    number of Runs, give or take one. Each Run is its own process, `runner.run`.

    Return 0 when done. Return QUOTA_STOP_STATUS on a sign of the quota, after
    the removal of the failed Run's row and diff. Return RUN_FAILED_STATUS
    when the Run process fails for another reason, for example an unknown Task.
    """
    diffs_dir = diffs_dir or results_path.parent / DIFFS_DIR_NAME
    pairs = [
        (task, variant)
        for task in tasks or all_tasks(tasks_dir)
        for variant in variants or all_variants(variants_dir, tasks_dir)
    ]
    for round_number in range(1, reps + 1):
        for task, variant in pairs:
            if _run_count(results_path, task, variant) >= round_number:
                continue
            rows_before = len(_read_rows(results_path))
            log_shows_quota, run_status = _run_one_in_process(
                task, variant, agent_command, results_path, diffs_dir, variants_dir, tasks_dir, poll_seconds,
            )
            # With a quota sign in the log, a Run with no cost is removed even when capped:
            # rate-limit retries can hold the agent until the time cap.
            failed = [
                index for index, row in enumerate(_read_rows(results_path))
                if index >= rows_before
                and (
                    _is_failed_run(row)
                    or (log_shows_quota and not row["cost_usd"].strip())
                    or _stream_is_bad(stream_path(diffs_dir, row["task"], row["variant"], row["rep"]))
                )
            ]
            if log_shows_quota or failed:
                _remove_rows(results_path, diffs_dir, failed)
                print(f"Stopped: the {task} {variant} Run shows a quota or rate-limit failure, or got no model answer."
                      f" Removed {len(failed)} row(s). Run the same command again after the quota resets.",
                      file=sys.stderr)
                return QUOTA_STOP_STATUS
            if run_status != 0:
                print(f"Stopped: the Run process failed on {task} {variant} with exit code {run_status}.",
                      file=sys.stderr)
                return RUN_FAILED_STATUS
    return 0


def _is_failed_run(row: dict) -> bool:
    """True for a Run with no cost or with MAX_FAILED_TURNS turns or fewer, unless a cap stopped it.

    A Run that `runner.run` killed at the time cap has no cost either. It is a real result, so it stays.
    """
    if row["capped"] == "true":
        return False
    turns = row["turns"].strip()
    return not row["cost_usd"].strip() or not turns or float(turns) <= MAX_FAILED_TURNS


def _stream_is_bad(path: Path) -> bool:
    """True when the saved stream shows a quota sign, or has no assistant event.

    A stream with no assistant event never got a model answer, so the Run is
    not a real result, even when `runner.run` capped it. A real capped Run
    has assistant events and stays. A missing stream file is no evidence, so
    the Run stays.

    Only the agent's own events count as a quota sign. Tool results and the
    text of a model answer can quote code that contains the same words.
    """
    if not path.exists():
        return False
    events = []
    for line in path.read_text(errors="replace").splitlines():
        try:
            event = json.loads(line)
        except ValueError:
            continue
        if isinstance(event, dict):
            events.append(event)
    return any(_shows_quota(event) for event in events) or not any(e.get("type") == "assistant" for e in events)


def _shows_quota(event: dict) -> bool:
    kind = event.get("type")
    if kind == "rate_limit_event":
        return (event.get("rate_limit_info") or {}).get("status") == "rejected"
    if kind == "assistant":
        # The agent writes its quota message as a synthetic assistant event.
        if (event.get("message") or {}).get("model") != "<synthetic>":
            return False
    elif kind != "result":
        return False
    return bool(STREAM_QUOTA_PATTERN.search(json.dumps(event)))


def _remove_rows(results_path: Path, diffs_dir: Path, indexes: list[int]) -> None:
    """Rewrite the results file without the rows at these indexes, then delete their diffs and streams."""
    if not indexes:
        return
    with results_path.open(newline="") as file:
        reader = csv.DictReader(file)
        header = reader.fieldnames
        rows = list(reader)
    removed = [rows[index] for index in indexes]
    # Write a new file, then swap it in, so a crash cannot leave the results half written.
    new_path = results_path.with_name(results_path.name + ".new")
    with new_path.open("w", newline="") as file:
        writer = csv.DictWriter(file, fieldnames=header)
        writer.writeheader()
        writer.writerows(row for index, row in enumerate(rows) if index not in indexes)
    os.replace(new_path, results_path)
    for row in removed:
        diff_path(diffs_dir, row["task"], row["variant"], row["rep"]).unlink(missing_ok=True)
        stream_path(diffs_dir, row["task"], row["variant"], row["rep"]).unlink(missing_ok=True)


def _run_count(results_path: Path, task: str, variant: str) -> int:
    return sum(1 for row in _read_rows(results_path) if row["task"] == task and row["variant"] == variant)


def _read_rows(results_path: Path) -> list[dict]:
    if not results_path.exists():
        return []
    with results_path.open(newline="") as file:
        return list(csv.DictReader(file))


def _run_one_in_process(
    task: str, variant: str, agent_command: list[str], results_path: Path, diffs_dir: Path,
    variants_dir: Path, tasks_dir: Path, poll_seconds: float,
) -> tuple[bool, int]:
    """Run one Run in a Run process with its own process group.

    Return whether the log shows a quota sign, and the exit code of that process. The
    round runner reads the log every poll_seconds. When the log shows that the quota
    is gone, the round runner stops the Run process, so the Run never records a row.
    """
    command = [
        sys.executable, "-m", "runner.run", "--reps", "1",
        "--agent-command", shlex.join(agent_command),
        "--tasks", task, "--variants", variant,
        "--out", str(results_path), "--diffs-dir", str(diffs_dir),
        "--variants-dir", str(variants_dir), "--tasks-dir", str(tasks_dir),
    ]
    with tempfile.TemporaryDirectory() as tmp:
        # The Run process writes the log through its own file handle and the round runner
        # reads it through another, so a read never moves the write position.
        log_path = Path(tmp) / "run.log"
        with log_path.open("w") as log:
            process = subprocess.Popen(
                command, cwd=REPO_ROOT, stdout=log, stderr=subprocess.STDOUT, start_new_session=True,
            )
        try:
            while not _finished_within(process, poll_seconds) and not QUOTA_GONE_PATTERN.search(_read_log(log_path)):
                pass
        finally:
            _stop(process)
        log_text = _read_log(log_path)
    sys.stdout.write(log_text)
    return bool(QUOTA_PATTERN.search(log_text)), process.returncode


def _finished_within(process: subprocess.Popen, seconds: float) -> bool:
    try:
        process.wait(timeout=seconds)
    except subprocess.TimeoutExpired:
        return False
    return True


def _read_log(log_path: Path) -> str:
    return log_path.read_text(errors="replace")


def _stop(process: subprocess.Popen) -> None:
    """Stop a Run process that still runs, and its agent.

    SIGTERM goes first, so the Run process kills the agent's own process group.
    If the Run process does not exit in STOP_GRACE_SECONDS, SIGKILL goes to the
    process group of the Run. The agent can then outlive that process.
    """
    if process.poll() is not None:
        return
    kill_process_group(process.pid, signal.SIGTERM)
    try:
        process.wait(timeout=STOP_GRACE_SECONDS)
    except subprocess.TimeoutExpired:
        kill_process_group(process.pid, signal.SIGKILL)
        process.wait()


def main() -> None:
    # On SIGTERM the round runner stops the running Run process before it exits.
    signal.signal(signal.SIGTERM, exit_on_sigterm)
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    add_experiment_arguments(parser)
    parser.add_argument("--reps", type=int, required=True, help="Runs each Task and variant should reach")
    args = parser.parse_args()
    sys.exit(run_rounds(
        args.reps, agent_command_from(args), args.out, args.diffs_dir, args.variants_dir, args.tasks_dir,
        args.tasks, args.variants,
    ))


if __name__ == "__main__":
    main()
