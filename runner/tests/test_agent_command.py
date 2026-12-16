"""Check how the runner reads the agent output, caps the agent and hides the Task and variant from it.

The tests use stub agent scripts.

No test here calls a real model.
"""

import json
import sys
import time
from pathlib import Path

from functools import partial

from runner.run import AGENT_COMMAND, REFERENCE_AGENT, REPO_ROOT, VARIANTS_DIR, run_one as _run_one

SMALL_TASKS_DIR = REPO_ROOT / "tasks" / "small"
run_one = partial(_run_one, tasks_dir=SMALL_TASKS_DIR)

TASK = "01-bulk-discount"


def _stub_agent(tmp_path: Path, source: str) -> list[str]:
    script = tmp_path / "stub_agent.py"
    script.write_text(source)
    return [sys.executable, str(script)]


def _json_printing_agent(tmp_path: Path, result: dict) -> list[str]:
    return _stub_agent(
        tmp_path,
        f"""
import subprocess
subprocess.run({REFERENCE_AGENT!r}, check=True)
print({json.dumps(result)!r})
""",
    )


def test_cost_turns_and_duration_come_from_the_agent_json(tmp_path):
    agent = _json_printing_agent(tmp_path, {
        "type": "result", "subtype": "success", "is_error": False,
        "total_cost_usd": 0.1234, "num_turns": 7, "duration_ms": 65432,
    })

    row = run_one(TASK, "small-clean-codebase", rep=1, agent_command=agent)

    assert row["passed"] is True
    assert row["cost_usd"] == 0.1234
    assert row["turns"] == 7
    assert row["duration_s"] == 65.432
    assert row["capped"] is False


def _stream_printing_agent(tmp_path: Path, lines: list[str]) -> list[str]:
    return _stub_agent(
        tmp_path,
        f"""
import subprocess
subprocess.run({REFERENCE_AGENT!r}, check=True)
for line in {lines!r}:
    print(line)
""",
    )


def _tool_use(name: str, file_path: str) -> dict:
    return {"type": "tool_use", "id": "t", "name": name, "input": {"file_path": file_path}}


def _tool(name: str, **tool_input: str) -> dict:
    return {"type": "tool_use", "id": "t", "name": name, "input": tool_input}


def _assistant(*content: dict) -> str:
    return json.dumps({"type": "assistant", "message": {"role": "assistant", "content": list(content)}})


def test_tokens_and_files_read_come_from_the_agent_stream(tmp_path):
    agent = _stream_printing_agent(tmp_path, [
        json.dumps({"type": "system", "subtype": "init"}),
        _assistant({"type": "text", "text": "Looking."}, _tool_use("Read", "invoicing/pricing.py")),
        "not json at all",
        _assistant(
            _tool_use("Read", "./invoicing/pricing.py"),
            _tool_use("Read", "invoicing/discounts.py"),
            _tool_use("Edit", "invoicing/totals.py"),
        ),
        json.dumps({"type": "user", "message": {"content": [{"type": "tool_result", "content": "ok"}]}}),
        json.dumps({
            "type": "result", "subtype": "success", "total_cost_usd": 0.2, "num_turns": 5, "duration_ms": 9000,
            "usage": {
                "input_tokens": 100, "output_tokens": 50,
                "cache_creation_input_tokens": 20, "cache_read_input_tokens": 300,
            },
        }),
    ])

    row = run_one(TASK, "small-clean-codebase", rep=1, agent_command=agent)

    assert row["passed"] is True
    assert (row["cost_usd"], row["turns"], row["duration_s"]) == (0.2, 5, 9.0)
    assert row["input_tokens"] == 420
    assert row["output_tokens"] == 50
    assert row["cache_read_tokens"] == 300
    assert row["cache_write_tokens"] == 20
    assert row["files_read"] == 2


def test_files_read_counts_grep_on_a_file_and_bash_file_reads_and_searches_count_navigation(tmp_path):
    agent = _stream_printing_agent(tmp_path, [
        _assistant(
            _tool("Read", file_path="invoicing/pricing.py"),
            _tool("Grep", pattern="def", path="invoicing/discounts.py"),
            _tool("Grep", pattern="def", path="invoicing"),
            _tool("Grep", pattern="def"),
            _tool("Glob", pattern="**/*.py"),
        ),
        _assistant(
            _tool("Bash", command="cat invoicing/tax.py | head -5"),
            _tool("Bash", command="sed -n '1,20p' invoicing/totals.py"),
            _tool("Bash", command="head -n 3 invoicing/pricing.py invoicing/money.py"),
            _tool("Bash", command="grep -n total invoicing/render.py"),
            _tool("Bash", command="ls invoicing"),
            _tool("Bash", command="find . -name '*.py'"),
            _tool("Bash", command="cat invoicing/missing.py"),
            _tool("Bash", command="cat ../outside.py"),
            _tool("Bash", command="python3 -m pytest"),
            _tool("Bash", command="cat 'unclosed"),
            _tool("Bash", command="cd invoicing && cat catalog.py"),
            _tool("Bash", command="grep pricing.py invoicing/errors.py"),
            _tool("Bash", command="PYTHONPATH=. rg -n total invoicing/customer.py"),
        ),
        json.dumps({"type": "result", "subtype": "success", "total_cost_usd": 0.1, "num_turns": 2}),
    ])

    row = run_one(TASK, "small-clean-codebase", rep=1, agent_command=agent)

    # pricing, discounts, tax, totals, money, render, catalog, errors. Directories, missing and outside
    # paths do not count. The grep pattern "pricing.py" is not a file. rg is a search, not a file read.
    assert row["files_read"] == 8
    # Grep x3, Glob x1, Bash grep, ls, find, grep, rg.
    assert row["searches"] == 9


def test_result_event_without_usage_leaves_tokens_empty(tmp_path):
    agent = _stream_printing_agent(tmp_path, [
        json.dumps({"type": "result", "subtype": "success", "total_cost_usd": 0.1, "num_turns": 1}),
    ])

    row = run_one(TASK, "small-clean-codebase", rep=1, agent_command=agent)

    assert row["cost_usd"] == 0.1
    assert row["input_tokens"] is None
    assert row["output_tokens"] is None
    assert row["files_read"] == 0
    assert row["searches"] == 0


def test_a_single_json_object_without_a_type_still_gives_cost_and_turns(tmp_path):
    agent = _stream_printing_agent(tmp_path, [
        json.dumps({"total_cost_usd": 0.3, "num_turns": 4, "duration_ms": 2000}),
    ])

    row = run_one(TASK, "small-clean-codebase", rep=1, agent_command=agent)

    assert (row["cost_usd"], row["turns"], row["duration_s"]) == (0.3, 4, 2.0)
    assert row["files_read"] is None
    assert row["stream"] == '{"total_cost_usd": 0.3, "num_turns": 4, "duration_ms": 2000}\n'
    assert row["searches"] is None


def test_default_agent_command_streams_events_so_read_calls_can_be_counted():
    command = " ".join(AGENT_COMMAND)

    assert "--output-format stream-json --verbose" in command


def test_agent_cannot_learn_the_task_name_or_variant_from_its_environment(tmp_path):
    seen = tmp_path / "seen.json"
    env_dumping_agent = _stub_agent(
        tmp_path,
        f"""
import json, os, pathlib
pathlib.Path({str(seen)!r}).write_text(json.dumps({{"env": dict(os.environ), "cwd": os.getcwd()}}))
""",
    )

    for variant in ("small-clean-codebase", "small-messy-codebase"):
        run_one(TASK, variant, rep=1, agent_command=env_dumping_agent)
        observed = json.loads(seen.read_text())

        assert not [name for name in observed["env"] if name.startswith("EVAL_")]
        assert not [value for value in observed["env"].values() if TASK in value or str(VARIANTS_DIR) in value]
        assert Path(observed["cwd"]).name == "subject_app"
        assert variant not in observed["cwd"]


def test_run_that_hits_the_turn_cap_fails_with_capped_true_and_keeps_its_cost(tmp_path):
    agent = _json_printing_agent(tmp_path, {
        "type": "result", "subtype": "error_max_turns", "is_error": True,
        "total_cost_usd": 0.5, "num_turns": 41, "duration_ms": 300000,
    })

    row = run_one(TASK, "small-clean-codebase", rep=1, agent_command=agent)

    assert row["hidden_passed"] is True
    assert row["visible_passed"] is True
    assert row["passed"] is False
    assert row["capped"] is True
    assert row["cost_usd"] == 0.5
    assert row["turns"] == 41


def _result(subtype: str, cost: float, turns: int, duration_ms: int, input_tokens: int, output_tokens: int) -> str:
    return json.dumps({
        "type": "result", "subtype": subtype, "total_cost_usd": cost, "num_turns": turns, "duration_ms": duration_ms,
        "usage": {
            "input_tokens": input_tokens, "output_tokens": output_tokens,
            "cache_creation_input_tokens": 0, "cache_read_input_tokens": 0,
        },
    })


# A background task that finishes after the agent's answer makes the agent answer
# again, and that answer ends in its own result event. total_cost_usd counts the
# whole session. num_turns, duration_ms and usage count only the answer since the
# last result. A probe of Claude Code 2.1.341 on 2026-12-10 showed this.
def test_a_stream_with_two_results_adds_up_turns_tokens_and_time_and_keeps_the_last_cost(tmp_path):
    agent = _stream_printing_agent(tmp_path, [
        _result("success", 0.3, 30, 60000, 100, 10),
        _result("success", 0.5, 20, 40000, 200, 20),
    ])

    row = run_one(TASK, "small-clean-codebase", rep=1, agent_command=agent)

    assert (row["cost_usd"], row["turns"], row["duration_s"]) == (0.5, 50, 100.0)
    assert (row["input_tokens"], row["output_tokens"]) == (300, 30)
    assert row["capped"] is False


def test_a_turn_cap_in_an_earlier_result_marks_the_run_capped(tmp_path):
    agent = _stream_printing_agent(tmp_path, [
        _result("error_max_turns", 0.4, 41, 60000, 100, 10),
        _result("success", 0.5, 3, 5000, 100, 10),
    ])

    row = run_one(TASK, "small-clean-codebase", rep=1, agent_command=agent)

    assert row["capped"] is True
    assert row["passed"] is False
    assert row["turns"] == 44


def test_agent_runs_with_background_tasks_turned_off(tmp_path):
    # A background task makes the agent answer again, with a fresh Turn cap.
    seen = tmp_path / "seen.json"
    env_dumping_agent = _stub_agent(
        tmp_path, f"import json, os, pathlib\npathlib.Path({str(seen)!r}).write_text(json.dumps(dict(os.environ)))\n"
    )

    run_one(TASK, "small-clean-codebase", rep=1, agent_command=env_dumping_agent)

    assert json.loads(seen.read_text())["CLAUDE_CODE_DISABLE_BACKGROUND_TASKS"] == "1"


def test_run_that_hits_the_timeout_fails_with_capped_true_and_empty_stats(tmp_path):
    hanging_agent = _stub_agent(
        tmp_path,
        f"""
import subprocess, sys, time
subprocess.run({REFERENCE_AGENT!r}, check=True)
subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)"])
print("working", flush=True)
time.sleep(60)
""",
    )

    started = time.monotonic()
    row = run_one(TASK, "small-clean-codebase", rep=1, agent_command=hanging_agent, timeout_s=1)

    assert time.monotonic() - started < 20
    assert row["hidden_passed"] is True
    assert row["passed"] is False
    assert row["capped"] is True
    assert row["cost_usd"] is None
    assert row["turns"] is None
    assert row["duration_s"] is None
    assert row["input_tokens"] is None
    assert row["output_tokens"] is None
    assert row["files_read"] is None
    assert row["searches"] is None
    assert row["files_changed"] > 0
    assert row["diff"] != ""



def test_run_ends_when_the_agent_exits_even_if_a_child_it_left_holds_its_output(tmp_path):
    agent = _stub_agent(
        tmp_path,
        f"""
import json, subprocess, sys
subprocess.run({REFERENCE_AGENT!r}, check=True)
subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)"])
print(json.dumps({{"type": "result", "subtype": "success", "total_cost_usd": 0.01, "num_turns": 2, "duration_ms": 1000}}))
""",
    )

    started = time.monotonic()
    row = run_one(TASK, "small-clean-codebase", rep=1, agent_command=agent, timeout_s=30)

    assert time.monotonic() - started < 20
    assert row["passed"] is True
    assert row["capped"] is False
    assert row["turns"] == 2
