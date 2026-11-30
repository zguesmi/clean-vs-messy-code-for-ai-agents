"""Run every Task on every variant, a few reps each, and append one CSV row per Run.

Usage: python3 -m harness.run [--agent-command CMD | --fake-agent NAME] [--tasks ...]
       [--variants ...] [--reps N] [--out PATH]
"""

import argparse
import csv
import json
import os
import shlex
import shutil
import signal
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

# The agent command seam. The harness runs this command in the Run's working copy
# and sends the Task text on stdin. It tells the agent nothing else, so the agent
# cannot learn which variant it works on. To try another agent, change only this
# command. The harness reads these fields from the JSON result that Claude Code
# prints last: total_cost_usd, num_turns, duration_ms and subtype. A new agent
# that prints them too gets cost, turns, duration and the turn cap recorded.
# Otherwise those fields are left empty.
AGENT_COMMAND = [
    "claude", "--print",
    "--model", "claude-sonnet-5-5",
    "--output-format", "json",
    "--max-turns", "40",
    # Edits are allowed. Shell commands other than Python and pytest would need
    # a prompt, and with no one to answer, they are denied. Python itself can
    # still do anything the user can do, so this is not a security boundary.
    "--permission-mode", "acceptEdits",
    "--permission-prompts", "none",
    "--tools", "Read,Edit,Write,Glob,Grep,Bash",
    "--allowedTools", "Bash(python *),Bash(python3 *),Bash(pytest *),Bash(pytest)",
    # Isolation from this machine's setup. --restricted ignores user, project and
    # local settings files and keeps the file tools inside the working copy.
    # --safe-mode skips CLAUDE.md, memory, skills, installed plugins, hooks and MCP servers.
    # --strict-mcp-config with no --mcp-config loads no MCP server at all.
    "--restricted",
    "--safe-mode",
    "--strict-mcp-config",
    "--disable-slash-commands",
    "--no-session-persistence",
]

# Wall-clock cap per Run. A Run that hits it is killed and recorded as capped.
# The 40-turn cap is in AGENT_COMMAND, because the agent enforces it.
AGENT_TIMEOUT_S = 15 * 60

# The "subtype" of the agent's JSON result when it stopped at its turn cap.
TURN_CAP_SUBTYPE = "error_max_turns"

# Environment variables the agent never sees. They link a Claude Code started
# from inside another Claude Code session to its parent session.
DROPPED_ENV_PREFIXES = ("CLAUDE_CODE_SESSION", "CLAUDE_CODE_CHILD", "CLAUDE_CODE_MESSAGING")
DROPPED_ENV_NAMES = {
    "OLDPWD", "CLAUDECODE", "CLAUDE_PID", "CLAUDE_CODE_ENTRYPOINT",
    "CLAUDE_MODEL", "CLAUDE_EFFORT", "CLAUDE_REASONING_EFFORT", "AI_AGENT",
}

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


def run_one(
    task: str, variant: str, rep: int, agent_command: list[str], timeout_s: float = AGENT_TIMEOUT_S,
) -> dict:
    with tempfile.TemporaryDirectory() as tmp:
        workdir = Path(tmp) / WORKDIR_NAME
        shutil.copytree(VARIANTS_DIR / variant, workdir, ignore=_ignore_caches)
        agent_stats = _run_agent(agent_command, task, workdir, timeout_s)
        _replace_dir(VARIANTS_DIR / variant / VISIBLE_TESTS_DIR_NAME, workdir / VISIBLE_TESTS_DIR_NAME)
        _replace_dir(TASKS_DIR / task / HIDDEN_TESTS_DIR_NAME, workdir / HIDDEN_TESTS_DIR_NAME)
        visible_passed = _tests_pass(workdir, VISIBLE_TESTS_DIR_NAME)
        hidden_passed = _tests_pass(workdir, HIDDEN_TESTS_DIR_NAME)
    return {
        "task": task,
        "variant": variant,
        "rep": rep,
        "passed": hidden_passed and visible_passed and not agent_stats["capped"],
        "hidden_passed": hidden_passed,
        "visible_passed": visible_passed,
        **agent_stats,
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


def _run_agent(agent_command: list[str], task: str, workdir: Path, timeout_s: float) -> dict:
    """Run the agent on the Task and return its stats for the result row."""
    task_text = (TASKS_DIR / task / "task.md").read_text()
    # The harness waits for the agent process, not for its output to close, so a
    # child process that keeps stdout open cannot block it. A new session puts
    # the agent and the processes it starts in one process group, so one kill
    # stops them all.
    with tempfile.TemporaryFile(mode="w+") as stdout_file:
        agent = subprocess.Popen(
            agent_command, cwd=workdir, env=_agent_env(workdir), text=True,
            stdin=subprocess.PIPE, stdout=stdout_file, start_new_session=True,
        )
        try:
            agent.stdin.write(task_text)
            agent.stdin.close()
        except BrokenPipeError:
            pass  # The agent exited without reading the Task.
        try:
            agent.wait(timeout=timeout_s)
        except subprocess.TimeoutExpired:
            _kill_process_group(agent.pid)
            agent.wait()
            print(f"agent killed after {timeout_s} s", file=sys.stderr)
            return {**_agent_stats({}), "capped": True}
        # Processes the agent left running must not change the working copy during grading.
        _kill_process_group(agent.pid)
        stdout_file.seek(0)
        stdout = stdout_file.read()
    if agent.returncode != 0:
        print(f"agent exited with code {agent.returncode}: {stdout[-500:]}", file=sys.stderr)
    return _agent_stats(_parse_agent_json(stdout))


def _kill_process_group(group_id: int) -> None:
    try:
        os.killpg(group_id, signal.SIGKILL)
    except ProcessLookupError:
        pass


def _agent_env(workdir: Path) -> dict[str, str]:
    """The harness environment minus anything that names the Task or variant.

    Also drops the variables a parent Claude Code session sets, so an agent
    started from inside one runs as a fresh, unlinked session.
    """
    env = {
        name: value for name, value in os.environ.items()
        if not name.startswith(DROPPED_ENV_PREFIXES) and name not in DROPPED_ENV_NAMES
    }
    env["PWD"] = str(workdir)
    return env


def _parse_agent_json(stdout: str) -> dict:
    """Return the agent's JSON result, or an empty dict if it printed none."""
    lines = [line for line in stdout.splitlines() if line.strip()]
    if not lines:
        return {}
    try:
        parsed = json.loads(lines[-1])
    except json.JSONDecodeError:
        return {}
    return parsed if isinstance(parsed, dict) else {}


def _agent_stats(agent_json: dict) -> dict:
    duration_ms = agent_json.get("duration_ms")
    return {
        "cost_usd": agent_json.get("total_cost_usd"),
        "turns": agent_json.get("num_turns"),
        "duration_s": None if duration_ms is None else duration_ms / 1000,
        "capped": agent_json.get("subtype") == TURN_CAP_SUBTYPE,
    }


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
    else:
        agent_command = AGENT_COMMAND
    run_experiment(args.tasks, args.variants, args.reps, agent_command, args.out)


if __name__ == "__main__":
    main()
