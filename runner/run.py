"""Run every Task on every variant, a few reps each, and append one CSV row per Run.

Usage: python3 -m runner.run [--agent-command CMD | --fake-agent NAME] [--tasks ...]
       [--variants ...] [--reps N] [--out PATH] [--diffs-dir PATH]
       [--variants-dir PATH] [--tasks-dir PATH]
"""

import argparse
import csv
import difflib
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
TASKS_DIR = REPO_ROOT / "tasks" / "large"
# Variant folders start with the size of the app they hold, and each Tasks folder
# only fits one size. The default variants are the ones that fit --tasks-dir.
VARIANT_PREFIX_BY_TASKS_DIR = {"small": "small-", "large": "large-"}
FAKE_AGENTS_DIR = Path(__file__).resolve().parent / "fake_agents"

REFERENCE_AGENT = [sys.executable, str(FAKE_AGENTS_DIR / "apply_reference.py")]
DO_NOTHING_AGENT = [sys.executable, str(FAKE_AGENTS_DIR / "do_nothing.py")]
USAGE_LIMIT_AGENT = [sys.executable, str(FAKE_AGENTS_DIR / "usage_limit.py")]
FAKE_AGENTS = {"reference": REFERENCE_AGENT, "do-nothing": DO_NOTHING_AGENT, "usage-limit": USAGE_LIMIT_AGENT}

# The agent command seam. The runner runs this command in the Run's working copy
# and sends the Task text on stdin. It tells the agent nothing else, so the agent
# cannot learn which variant it works on. To try another agent, change only this
# command. The runner reads the stream of JSON events that Claude Code prints,
# one per line. From the "result" events it reads total_cost_usd, num_turns,
# duration_ms, subtype and usage. _merge_results joins a stream that has several
# result events. From the "assistant" events it counts the distinct files it
# looked at and the number of search calls. A new agent that prints the same
# events gets the same columns recorded. An agent that prints one JSON object
# with total_cost_usd, num_turns, duration_ms and subtype, and no "type", gets
# those recorded. Otherwise those columns are left empty.
AGENT_COMMAND = [
    "claude", "--print",
    "--model", "claude-sonnet-5-5",
    "--output-format", "stream-json", "--verbose",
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
# The environment variable RUNNER_AGENT_TIMEOUT_S replaces it, so tests can use a short cap.
AGENT_TIMEOUT_S = float(os.environ.get("RUNNER_AGENT_TIMEOUT_S", 15 * 60))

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
DEFAULT_RESULTS_PATH = REPO_ROOT / "results" / "large" / "results.csv"
DEFAULT_REPS = 3
COLUMNS = [
    "task", "variant", "rep", "passed", "hidden_passed", "visible_passed",
    "cost_usd", "turns", "duration_s", "capped",
    "input_tokens", "output_tokens", "cache_read_tokens", "cache_write_tokens",
    "files_read", "searches", "files_changed", "lines_added", "lines_removed",
]
DIFFS_DIR_NAME = "diffs"


def run_experiment(
    tasks: list[str],
    variants: list[str],
    reps: int,
    agent_command: list[str],
    results_path: Path = DEFAULT_RESULTS_PATH,
    diffs_dir: Path | None = None,
    variants_dir: Path = VARIANTS_DIR,
    tasks_dir: Path = TASKS_DIR,
) -> None:
    """Run the experiment. Diffs go to diffs_dir, by default a "diffs" folder next to the results file.

    Rep numbers continue after the highest rep already in the results file for
    that Task and variant, so a second experiment never replaces a saved diff.
    """
    diffs_dir = diffs_dir or results_path.parent / DIFFS_DIR_NAME
    for task in tasks:
        for variant in variants:
            first_rep = _highest_rep(results_path, task, variant) + 1
            for rep in range(first_rep, first_rep + reps):
                row = run_one(task, variant, rep, agent_command, variants_dir=variants_dir, tasks_dir=tasks_dir)
                # The row goes first, so a failed diff write cannot lose a paid Run.
                # SIGTERM waits until both are written, so a stop never leaves half a row.
                signal.pthread_sigmask(signal.SIG_BLOCK, {signal.SIGTERM})
                try:
                    _append_row(results_path, row)
                    _save_diff(diffs_dir, row)
                finally:
                    signal.pthread_sigmask(signal.SIG_UNBLOCK, {signal.SIGTERM})
                print(f"{task} {variant} rep {rep}: {'passed' if row['passed'] else 'failed'}")


def run_one(
    task: str, variant: str, rep: int, agent_command: list[str], timeout_s: float = AGENT_TIMEOUT_S,
    variants_dir: Path = VARIANTS_DIR, tasks_dir: Path = TASKS_DIR,
) -> dict:
    with tempfile.TemporaryDirectory() as tmp:
        workdir = Path(tmp) / WORKDIR_NAME
        variant_dir = variants_dir / variant
        shutil.copytree(variant_dir, workdir, ignore=_ignore_caches)
        agent_stats = _run_agent(agent_command, task, workdir, timeout_s, tasks_dir)
        # Taken before the runner copies in tests, so the diff holds only the agent's changes.
        diff = _diff_against(variant_dir, workdir)
        _replace_dir(variant_dir / VISIBLE_TESTS_DIR_NAME, workdir / VISIBLE_TESTS_DIR_NAME)
        _replace_dir(tasks_dir / task / HIDDEN_TESTS_DIR_NAME, workdir / HIDDEN_TESTS_DIR_NAME)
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
        **diff,
    }


def _highest_rep(results_path: Path, task: str, variant: str) -> int:
    if not results_path.exists():
        return 0
    with results_path.open(newline="") as file:
        reps = [
            int(row["rep"]) for row in csv.DictReader(file)
            if row["task"] == task and row["variant"] == variant and row["rep"].isdigit()
        ]
    return max(reps, default=0)


def diff_path(diffs_dir: Path, task: str, variant: str, rep: int | str) -> Path:
    """Where the diff of one Run goes: <diffs_dir>/<task>/<variant>-rep<rep>.diff."""
    return diffs_dir / task / f"{variant}-rep{rep}.diff"


def stream_path(diffs_dir: Path, task: str, variant: str, rep: int | str) -> Path:
    """Where the raw agent stdout of one Run goes: <diffs_dir>/<task>/<variant>-rep<rep>.jsonl."""
    return diffs_dir / task / f"{variant}-rep{rep}.jsonl"


def _save_diff(diffs_dir: Path, row: dict) -> None:
    path = diff_path(diffs_dir, row["task"], row["variant"], row["rep"])
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(row["diff"], encoding="utf-8")
    stream_path(diffs_dir, row["task"], row["variant"], row["rep"]).write_text(row["stream"], encoding="utf-8")


def _append_row(results_path: Path, row: dict) -> None:
    results_path.parent.mkdir(parents=True, exist_ok=True)
    _add_missing_columns(results_path)
    write_header = not results_path.exists()
    with results_path.open("a", newline="") as file:
        writer = csv.DictWriter(file, fieldnames=COLUMNS)
        if write_header:
            writer.writeheader()
        writer.writerow({column: _csv_value(row[column]) for column in COLUMNS})


def _add_missing_columns(results_path: Path) -> None:
    """Rewrite a results file from before the current columns, leaving the new columns empty."""
    if not results_path.exists():
        return
    with results_path.open(newline="") as file:
        reader = csv.DictReader(file)
        header = reader.fieldnames or []
        rows = list(reader)
    if header == COLUMNS:
        return
    unknown = [column for column in header if column not in COLUMNS]
    if unknown:
        sys.exit(f"{results_path} has columns the runner does not know: {unknown}")
    if any(None in row for row in rows):
        sys.exit(f"{results_path} has a row with more values than its header")
    # Write a new file, then swap it in, so a crash cannot leave the results half written.
    new_path = results_path.with_name(results_path.name + ".new")
    with new_path.open("w", newline="") as file:
        writer = csv.DictWriter(file, fieldnames=COLUMNS, restval="")
        writer.writeheader()
        writer.writerows(rows)
    os.replace(new_path, results_path)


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


CACHE_DIR_NAMES = ("__pycache__", ".pytest_cache")


def _ignore_caches(_dir: str, names: list[str]) -> list[str]:
    return [name for name in names if name in CACHE_DIR_NAMES]


def _diff_against(original: Path, workdir: Path) -> dict:
    """The unified diff from the untouched variant to the working copy, and its size.

    Cache folders are skipped. A file that is not UTF-8 text counts as changed,
    with no line counts.
    """
    before, after = _files_under(original), _files_under(workdir)
    chunks, files_changed, lines_added, lines_removed = [], 0, 0, 0
    for path in sorted(before.keys() | after.keys()):
        old_bytes, new_bytes = before.get(path), after.get(path)
        if old_bytes == new_bytes:
            continue
        files_changed += 1
        old_name = "/dev/null" if old_bytes is None else f"a/{path}"
        new_name = "/dev/null" if new_bytes is None else f"b/{path}"
        try:
            old_lines = _text_lines(old_bytes)
            new_lines = _text_lines(new_bytes)
        except UnicodeDecodeError:
            chunks.append(f"--- {old_name}\n+++ {new_name}\nBinary files differ\n")
            continue
        lines = list(difflib.unified_diff(old_lines, new_lines, old_name, new_name))
        # The first two lines are the file names, the rest are hunks.
        hunk_lines = lines[2:]
        lines_added += sum(line.startswith("+") for line in hunk_lines)
        lines_removed += sum(line.startswith("-") for line in hunk_lines)
        chunks.append("".join(
            line if line.endswith("\n") else line + "\n\\ No newline at end of file\n" for line in lines
        ))
    return {
        "files_changed": files_changed,
        "lines_added": lines_added,
        "lines_removed": lines_removed,
        "diff": "".join(chunks),
    }


def _files_under(directory: Path) -> dict[str, bytes]:
    return {
        path.relative_to(directory).as_posix(): path.read_bytes()
        for path in directory.rglob("*")
        if path.is_file() and not any(part in CACHE_DIR_NAMES for part in path.relative_to(directory).parts)
    }


def _text_lines(content: bytes | None) -> list[str]:
    """Lines split on newline only, as git does, each keeping its newline."""
    if content is None:
        return []
    parts = content.decode("utf-8").split("\n")
    lines = [part + "\n" for part in parts[:-1]]
    return lines + [parts[-1]] if parts[-1] else lines


def _run_agent(agent_command: list[str], task: str, workdir: Path, timeout_s: float, tasks_dir: Path) -> dict:
    """Run the agent on the Task and return its stats for the result row."""
    task_text = (tasks_dir / task / "task.md").read_text()
    # The runner waits for the agent process, not for its output to close, so a
    # child process that keeps stdout open cannot block it. A new session puts
    # the agent and the processes it starts in one process group, so one kill
    # stops them all.
    with tempfile.TemporaryFile(mode="w+") as stdout_file:
        agent = subprocess.Popen(
            agent_command, cwd=workdir, env=_agent_env(workdir), text=True,
            stdin=subprocess.PIPE, stdout=stdout_file, start_new_session=True,
        )
        try:
            try:
                agent.stdin.write(task_text)
                agent.stdin.close()
            except BrokenPipeError:
                pass  # The agent exited without reading the Task.
            agent.wait(timeout=timeout_s)
        except subprocess.TimeoutExpired:
            kill_process_group(agent.pid)
            agent.wait()
            print(f"agent killed after {timeout_s} s", file=sys.stderr)
            stdout_file.seek(0)
            return {**_agent_stats({}, None, None), "capped": True, "stream": stdout_file.read()}
        except BaseException:
            # Something stops the runner itself, for example the round runner.
            # The agent runs in its own session, so the runner must kill it.
            kill_process_group(agent.pid)
            raise
        # Processes the agent left running must not change the working copy during grading.
        kill_process_group(agent.pid)
        stdout_file.seek(0)
        stdout = stdout_file.read()
    if agent.returncode != 0:
        print(f"agent exited with code {agent.returncode}: {stdout[-500:]}", file=sys.stderr)
    return {**_agent_stats(*_parse_agent_stream(stdout, workdir)), "stream": stdout}


def kill_process_group(group_id: int, signal_number: int = signal.SIGKILL) -> None:
    try:
        os.killpg(group_id, signal_number)
    except ProcessLookupError:
        pass


def _agent_env(workdir: Path) -> dict[str, str]:
    """The runner environment minus anything that names the Task or variant.

    Also drops the variables a parent Claude Code session sets, so an agent
    started from inside one runs as a fresh, unlinked session.
    """
    env = {
        name: value for name, value in os.environ.items()
        if not name.startswith(DROPPED_ENV_PREFIXES) and name not in DROPPED_ENV_NAMES
    }
    env["PWD"] = str(workdir)
    # A background task that ends after the agent's answer makes the agent answer
    # again, and each answer gets the full --max-turns budget. With background
    # tasks off, the agent answers once, so the Turn cap holds for the whole Run.
    env["CLAUDE_CODE_DISABLE_BACKGROUND_TASKS"] = "1"
    return env


def _parse_agent_stream(stdout: str, workdir: Path) -> tuple[dict, int | None, int | None]:
    """Return the agent's result event, the number of distinct files it looked at and its search calls.

    Lines that are not JSON objects are skipped. Without a result event, both
    counts are None, and the result is the last line if it is a JSON object
    with no "type", else an empty dict.
    """
    events = []
    for line in stdout.splitlines():
        try:
            event = json.loads(line)
        except json.JSONDecodeError:
            continue
        if isinstance(event, dict):
            events.append(event)
    results = [event for event in events if event.get("type") == "result"]
    if results:
        calls = list(_tool_calls(events))
        return _merge_results(results), len(_files_read(calls, workdir)), _count_searches(calls)
    # An agent that prints one plain JSON object of stats, with no event stream.
    if events and "type" not in events[-1]:
        return events[-1], None, None
    return {}, None, None


# Fields of a result event that count only the answer since the previous result.
# The usage dict is per answer too. _merge_results adds it up key by key.
PER_ANSWER_FIELDS = ("num_turns", "duration_ms")


def _merge_results(results: list[dict]) -> dict:
    """Return one result event for the whole Run.

    The agent answers the Task, and answers again each time a background task
    finishes. Each answer ends in a result event. total_cost_usd counts the
    whole session, so the last one is kept. num_turns, duration_ms and usage
    count one answer, so they are added up. The subtype is the cap subtype if
    any answer hit the Turn cap, else the last subtype.
    """
    merged = dict(results[-1])
    for field in PER_ANSWER_FIELDS:
        values = [result[field] for result in results if isinstance(result.get(field), (int, float))]
        if values:
            merged[field] = sum(values)
    usages = [result["usage"] for result in results if isinstance(result.get("usage"), dict)]
    if usages:
        merged["usage"] = {
            key: sum(usage.get(key) or 0 for usage in usages)
            for key in {key for usage in usages for key, value in usage.items() if isinstance(value, (int, float))}
        }
    if any(result.get("subtype") == TURN_CAP_SUBTYPE for result in results):
        merged["subtype"] = TURN_CAP_SUBTYPE
    return merged


def _tool_calls(events: list[dict]):
    """Yield (tool name, input dict) for every tool_use block in the assistant events."""
    for event in events:
        if event.get("type") != "assistant":
            continue
        message = event.get("message")
        content = message.get("content") if isinstance(message, dict) else None
        for block in content if isinstance(content, list) else []:
            if isinstance(block, dict) and block.get("type") == "tool_use" and isinstance(block.get("name"), str):
                tool_input = block.get("input")
                yield block["name"], tool_input if isinstance(tool_input, dict) else {}


# Files read: a file counts once if the agent looked at its contents through
#   Read (file_path), Grep with a path that is a file, or a Bash command that
#   names it after cat, head, tail, less, nl, grep or sed -n.
# The path must exist as a file inside the working copy when the agent stops,
# so a file the agent read and then deleted or renamed is not counted.
# Directory searches (Grep over a directory, Glob, ls, find) list matches, not
# contents, so they do not count. Bash parsing splits on pipes and other
# operators with shlex. It is a best effort, so a complex command may be missed.
FILE_READING_COMMANDS = {"cat", "head", "tail", "less", "nl", "grep", "sed"}
SEARCH_COMMANDS = {"grep", "rg", "find", "ls"}


def _files_read(calls: list[tuple[str, dict]], workdir: Path) -> set[Path]:
    root = Path(os.path.realpath(workdir))
    files = set()
    for name, tool_input in calls:
        if name == "Read":
            candidates = [tool_input.get("file_path")]
        elif name == "Grep":
            candidates = [tool_input.get("path")]
        elif name == "Bash":
            candidates = _bash_file_arguments(tool_input.get("command"))
        else:
            continue
        for candidate in candidates:
            if not isinstance(candidate, str) or not candidate:
                continue
            # Relative and absolute paths to one file count once.
            path = Path(os.path.realpath(os.path.join(workdir, candidate)))
            if path.is_file() and path.is_relative_to(root):
                files.add(path)
    return files


def _bash_segments(command: object) -> list[list[str]]:
    """Split a shell command into word lists at |, ;, &, redirects and similar operators."""
    if not isinstance(command, str):
        return []
    lexer = shlex.shlex(command, posix=True, punctuation_chars=True)
    lexer.whitespace_split = True
    try:
        tokens = list(lexer)
    except ValueError:  # Unbalanced quote.
        return []
    segments: list[list[str]] = [[]]
    for token in tokens:
        if all(char in lexer.punctuation_chars for char in token):
            segments.append([])
        else:
            segments[-1].append(token)
    return [segment for segment in segments if segment]


def _bash_commands(command: object) -> list[tuple[str, list[str], str]]:
    """Each command in a shell line as (program, arguments, directory the command runs in).

    A leading VAR=value word is skipped. A "cd DIR" sets the directory for the
    commands after it.
    """
    commands, directory = [], ""
    for segment in _bash_segments(command):
        while segment and "=" in segment[0] and not segment[0].startswith("="):
            segment = segment[1:]
        if not segment:
            continue
        program, *args = segment
        if program == "cd" and args:
            directory = os.path.join(directory, args[0])
        else:
            commands.append((program, args, directory))
    return commands


def _bash_file_arguments(command: object) -> list[str]:
    """The words that could be file names after a file-reading command."""
    names = []
    for program, args, directory in _bash_commands(command):
        if program not in FILE_READING_COMMANDS or (program == "sed" and "-n" not in args):
            continue
        words, skip = [], False
        for arg in args:
            if skip:  # The value of head -n 3 or tail -c 10.
                skip = False
            elif arg in ("-n", "-c") and program in ("head", "tail"):
                skip = True
            elif not arg.startswith("-"):
                words.append(arg)
        # The first word of grep is its pattern and the first of sed is its script.
        if program in ("grep", "sed"):
            words = words[1:]
        names.extend(os.path.join(directory, word) for word in words)
    return names


def _count_searches(calls: list[tuple[str, dict]]) -> int:
    """Grep and Glob calls, plus Bash calls that run grep, rg, find or ls."""
    searches = 0
    for name, tool_input in calls:
        if name in ("Grep", "Glob"):
            searches += 1
        elif name == "Bash":
            searches += any(program in SEARCH_COMMANDS for program, _, _ in _bash_commands(tool_input.get("command")))
    return searches


def _agent_stats(result: dict, files_read: int | None, searches: int | None) -> dict:
    duration_ms = result.get("duration_ms")
    usage = result.get("usage")
    usage = usage if isinstance(usage, dict) else {}
    fresh_input = usage.get("input_tokens")
    cache_read = usage.get("cache_read_input_tokens")
    cache_write = usage.get("cache_creation_input_tokens")
    return {
        "cost_usd": result.get("total_cost_usd"),
        "turns": result.get("num_turns"),
        "duration_s": None if duration_ms is None else duration_ms / 1000,
        "capped": result.get("subtype") == TURN_CAP_SUBTYPE,
        # Input tokens count fresh input plus cache reads and cache writes.
        "input_tokens": None if fresh_input is None else fresh_input + (cache_read or 0) + (cache_write or 0),
        "output_tokens": usage.get("output_tokens"),
        "cache_read_tokens": cache_read,
        "cache_write_tokens": cache_write,
        "files_read": files_read,
        "searches": searches,
    }


def _tests_pass(workdir: Path, test_dir: str) -> bool:
    result = subprocess.run(
        [sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider", test_dir],
        cwd=workdir,
        capture_output=True,
        text=True,
    )
    return result.returncode == 0


def all_tasks(tasks_dir: Path = TASKS_DIR) -> list[str]:
    return _subdirectories(tasks_dir)


def all_variants(variants_dir: Path = VARIANTS_DIR, tasks_dir: Path = TASKS_DIR) -> list[str]:
    """The variants that fit tasks_dir: tasks/small takes small-*, tasks/large takes large-*, any other folder takes all."""
    prefix = VARIANT_PREFIX_BY_TASKS_DIR.get(tasks_dir.name, "")
    return [name for name in _subdirectories(variants_dir) if name.startswith(prefix)]


def _subdirectories(directory: Path) -> list[str]:
    return sorted(path.name for path in directory.iterdir() if path.is_dir())


def exit_on_sigterm(_signal_number=None, _frame=None) -> None:
    """A SIGTERM handler that raises SystemExit, so cleanup code runs on the way out."""
    sys.exit(128 + signal.SIGTERM)


def add_experiment_arguments(parser: argparse.ArgumentParser) -> None:
    """The flags that runner.run and runner.rounds share: the agent, Tasks, variants and output paths."""
    agent = parser.add_mutually_exclusive_group()
    agent.add_argument("--agent-command", help="agent command line, with absolute paths; overrides AGENT_COMMAND")
    agent.add_argument("--fake-agent", choices=FAKE_AGENTS, help="use a fake agent instead of AGENT_COMMAND")
    parser.add_argument("--tasks", nargs="+", help="Task names; default: every folder in --tasks-dir")
    parser.add_argument("--variants", nargs="+", help="variant names; default: the folders in --variants-dir that fit --tasks-dir"
                        " (small-* for tasks/small, large-* for tasks/large)")
    parser.add_argument("--variants-dir", type=Path, default=VARIANTS_DIR, help="folder of variants; default: variants/")
    parser.add_argument("--tasks-dir", type=Path, default=TASKS_DIR, help="folder of Tasks; default: tasks/large/")
    parser.add_argument("--out", type=Path, default=DEFAULT_RESULTS_PATH)
    parser.add_argument("--diffs-dir", type=Path, help='where to save each Run diff; default: a "diffs" folder next to --out')


def agent_command_from(args: argparse.Namespace) -> list[str]:
    if args.agent_command:
        return shlex.split(args.agent_command)
    if args.fake_agent:
        return FAKE_AGENTS[args.fake_agent]
    return AGENT_COMMAND


def main() -> None:
    # On SIGTERM the runner kills a running agent before it exits.
    signal.signal(signal.SIGTERM, exit_on_sigterm)
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    add_experiment_arguments(parser)
    parser.add_argument("--reps", type=int, default=DEFAULT_REPS)
    args = parser.parse_args()
    run_experiment(
        args.tasks or all_tasks(args.tasks_dir), args.variants or all_variants(args.variants_dir, args.tasks_dir),
        args.reps, agent_command_from(args), args.out, args.diffs_dir, args.variants_dir, args.tasks_dir,
    )


if __name__ == "__main__":
    main()
