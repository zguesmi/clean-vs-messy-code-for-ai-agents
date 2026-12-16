import csv
import json
import os
import subprocess
import sys
import time
from functools import partial
from pathlib import Path

from runner.rounds import RUN_FAILED_STATUS, QUOTA_STOP_STATUS, run_rounds as _run_rounds
from runner.run import DO_NOTHING_AGENT, REPO_ROOT, USAGE_LIMIT_AGENT, VARIANTS_DIR

SMALL_TASKS_DIR = REPO_ROOT / "tasks" / "small"
run_rounds = partial(_run_rounds, tasks_dir=SMALL_TASKS_DIR)

TASK = "01-bulk-discount"
INIT_EVENT = {"type": "system", "subtype": "init", "session_id": "s1"}
ASSISTANT_EVENT = {"type": "assistant", "message": {"role": "assistant", "content": [{"type": "text", "text": "ok"}]}}
RESULT_EVENT = {"type": "result", "subtype": "success", "total_cost_usd": 0.12, "num_turns": 9, "duration_ms": 1000}


def _agent_from_source(tmp_path: Path, source: str, name: str = "agent.py") -> list[str]:
    script = tmp_path / name
    script.write_text(source)
    return [sys.executable, str(script)]


def _paid_agent(tmp_path: Path) -> list[str]:
    """A fake agent that changes nothing and prints a result event like a real paid Run."""
    return _agent_from_source(tmp_path, f"""
import sys
sys.stdin.read()
print({json.dumps(INIT_EVENT)!r})
print({json.dumps(ASSISTANT_EVENT)!r})
print({json.dumps(RESULT_EVENT)!r})
""")


def _read_rows(results: Path) -> list[dict]:
    with results.open(newline="") as file:
        return list(csv.DictReader(file))


def test_rounds_run_one_rep_per_pair_until_every_pair_has_the_target(tmp_path):
    results = tmp_path / "results.csv"

    status = run_rounds(
        reps=2, agent_command=_paid_agent(tmp_path), results_path=results,
        tasks=[TASK], variants=["small-clean-codebase", "small-messy-codebase"], poll_seconds=0.1,
    )

    assert status == 0
    rows = _read_rows(results)
    assert [(row["variant"], row["rep"]) for row in rows] == [
        ("small-clean-codebase", "1"), ("small-messy-codebase", "1"), ("small-clean-codebase", "2"), ("small-messy-codebase", "2"),
    ]
    assert (tmp_path / "diffs" / TASK / "small-messy-codebase-rep2.diff").exists()


def _agent_that_hits_the_quota_after(tmp_path: Path, good_runs: int) -> list[str]:
    """A fake agent that makes good_runs paid Runs, then fails like the usage-limit fake agent."""
    counter = tmp_path / "runs.txt"
    return _agent_from_source(tmp_path, f"""
import json, pathlib, runpy, sys
counter = pathlib.Path({str(counter)!r})
done = int(counter.read_text()) if counter.exists() else 0
counter.write_text(str(done + 1))
if done >= {good_runs}:
    sys.argv = [{str(USAGE_LIMIT_AGENT[1])!r}]
    runpy.run_path(sys.argv[0], run_name="__main__")
sys.stdin.read()
print({json.dumps(ASSISTANT_EVENT)!r})
print({json.dumps(RESULT_EVENT)!r})
""", name="quota_agent.py")


def test_rounds_stop_on_a_usage_limit_error_and_remove_the_failed_run(tmp_path):
    results = tmp_path / "results.csv"

    status = run_rounds(
        reps=2, agent_command=_agent_that_hits_the_quota_after(tmp_path, good_runs=1), results_path=results,
        tasks=[TASK], variants=["small-clean-codebase", "small-messy-codebase"], poll_seconds=0.1,
    )

    assert status == QUOTA_STOP_STATUS
    assert [(row["variant"], row["rep"]) for row in _read_rows(results)] == [("small-clean-codebase", "1")]
    assert sorted(path.name for path in (tmp_path / "diffs" / TASK).iterdir()) == [
        "small-clean-codebase-rep1.diff", "small-clean-codebase-rep1.jsonl",
    ]


def test_rounds_kill_a_run_at_once_when_its_log_says_the_usage_limit_is_reached(tmp_path):
    results = tmp_path / "results.csv"
    pid_file = tmp_path / "agent.pid"
    retrying_agent = _agent_from_source(tmp_path, f"""
import os, pathlib, sys, time
sys.stdin.read()
pathlib.Path({str(pid_file)!r}).write_text(str(os.getpid()))
print("API Error: 429 usage_limit_reached", file=sys.stderr, flush=True)
time.sleep(120)
""")
    started = time.monotonic()

    status = run_rounds(
        reps=1, agent_command=retrying_agent, results_path=results,
        tasks=[TASK], variants=["small-clean-codebase"], poll_seconds=0.2,
    )

    assert status == QUOTA_STOP_STATUS
    assert time.monotonic() - started < 30
    assert not results.exists()
    agent_pid = int(pid_file.read_text())
    time.sleep(0.5)
    assert not _is_running(agent_pid)


def _is_running(pid: int) -> bool:
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    return True


def test_a_restart_after_the_quota_resets_continues_from_the_results_file(tmp_path):
    results = tmp_path / "results.csv"
    first = run_rounds(
        reps=2, agent_command=_agent_that_hits_the_quota_after(tmp_path, good_runs=1), results_path=results,
        tasks=[TASK], variants=["small-clean-codebase", "small-messy-codebase"], poll_seconds=0.1,
    )

    second = run_rounds(
        reps=2, agent_command=_paid_agent(tmp_path), results_path=results,
        tasks=[TASK], variants=["small-clean-codebase", "small-messy-codebase"], poll_seconds=0.1,
    )

    assert (first, second) == (QUOTA_STOP_STATUS, 0)
    assert [(row["variant"], row["rep"]) for row in _read_rows(results)] == [
        ("small-clean-codebase", "1"), ("small-messy-codebase", "1"), ("small-clean-codebase", "2"), ("small-messy-codebase", "2"),
    ]
    assert sorted(path.name for path in (tmp_path / "diffs" / TASK).iterdir()) == [
        "small-clean-codebase-rep1.diff", "small-clean-codebase-rep1.jsonl", "small-clean-codebase-rep2.diff", "small-clean-codebase-rep2.jsonl",
        "small-messy-codebase-rep1.diff", "small-messy-codebase-rep1.jsonl", "small-messy-codebase-rep2.diff", "small-messy-codebase-rep2.jsonl",
    ]


def test_rounds_stop_on_a_run_with_no_cost_even_without_an_error_message(tmp_path):
    results = tmp_path / "results.csv"

    status = run_rounds(
        reps=1, agent_command=DO_NOTHING_AGENT, results_path=results,
        tasks=[TASK], variants=["small-clean-codebase", "small-messy-codebase"], poll_seconds=0.1,
    )

    assert status == QUOTA_STOP_STATUS
    assert _read_rows(results) == []
    assert list((tmp_path / "diffs" / TASK).iterdir()) == []


def test_the_command_line_exits_with_the_quota_status_on_the_usage_limit_fake_agent(tmp_path):
    results = tmp_path / "out" / "results.csv"

    finished = subprocess.run(
        [sys.executable, "-m", "runner.rounds", "--fake-agent", "usage-limit", "--reps", "1",
         "--out", str(results), "--diffs-dir", str(tmp_path / "diffs"),
         "--variants-dir", str(VARIANTS_DIR), "--tasks-dir", str(SMALL_TASKS_DIR),
         "--tasks", TASK, "--variants", "small-clean-codebase"],
        cwd=Path(__file__).resolve().parent.parent, capture_output=True, text=True,
    )

    assert finished.returncode == QUOTA_STOP_STATUS, finished.stderr
    assert "usage_limit_reached" in finished.stdout
    assert not results.exists() or _read_rows(results) == []


def test_rounds_stop_with_status_1_when_the_run_process_fails(tmp_path):
    results = tmp_path / "results.csv"

    status = run_rounds(
        reps=1, agent_command=_paid_agent(tmp_path), results_path=results,
        tasks=["no-such-task"], variants=["small-clean-codebase"], poll_seconds=0.1,
    )

    assert status == RUN_FAILED_STATUS


def test_a_finished_run_that_logged_a_rate_limit_retry_keeps_its_row_but_the_rounds_stop(tmp_path):
    results = tmp_path / "results.csv"
    retried_agent = _agent_from_source(tmp_path, f"""
import sys
sys.stdin.read()
print("API Error: 529 overloaded_error, retrying", file=sys.stderr)
print({json.dumps(ASSISTANT_EVENT)!r})
print({json.dumps(RESULT_EVENT)!r})
""")

    status = run_rounds(
        reps=1, agent_command=retried_agent, results_path=results,
        tasks=[TASK], variants=["small-clean-codebase", "small-messy-codebase"], poll_seconds=0.1,
    )

    assert status == QUOTA_STOP_STATUS
    assert [(row["variant"], row["cost_usd"]) for row in _read_rows(results)] == [("small-clean-codebase", "0.12")]
    assert (tmp_path / "diffs" / TASK / "small-clean-codebase-rep1.diff").exists()


def test_rounds_stop_on_a_run_whose_stream_shows_the_quota_even_with_a_cost_and_many_turns(tmp_path):
    results = tmp_path / "results.csv"
    quota_event = {"type": "result", "subtype": "success", "is_error": True, "api_error_status": 429,
                   "api_error": "usage_limit_reached", "result": "You've hit your 5-hour limit",
                   "total_cost_usd": 0.177, "num_turns": 8, "duration_ms": 1000}
    # The agent exits with code 0 and logs nothing, so only the saved stream shows the quota.
    mid_run_quota_agent = _agent_from_source(tmp_path, f"""
import sys
sys.stdin.read()
print({json.dumps(INIT_EVENT)!r})
print({json.dumps(ASSISTANT_EVENT)!r})
print({json.dumps(quota_event)!r})
""")

    status = run_rounds(
        reps=1, agent_command=mid_run_quota_agent, results_path=results,
        tasks=[TASK], variants=["small-clean-codebase", "small-messy-codebase"], poll_seconds=0.1,
    )

    assert status == QUOTA_STOP_STATUS
    assert _read_rows(results) == []
    assert list((tmp_path / "diffs" / TASK).iterdir()) == []


def test_rounds_do_not_mistake_a_rate_limit_event_with_status_allowed_for_the_quota(tmp_path):
    results = tmp_path / "results.csv"
    event = {"type": "rate_limit_event", "rate_limit_info": {"status": "allowed"}}
    agent = _agent_from_source(tmp_path, f"""
import sys
sys.stdin.read()
print({json.dumps(INIT_EVENT)!r})
print({json.dumps(event)!r})
print({json.dumps(ASSISTANT_EVENT)!r})
print({json.dumps(RESULT_EVENT)!r})
""")

    status = run_rounds(
        reps=1, agent_command=agent, results_path=results, tasks=[TASK], variants=["small-clean-codebase"], poll_seconds=0.1,
    )

    assert status == 0
    assert len(_read_rows(results)) == 1


def test_rounds_stop_on_a_run_whose_stream_has_no_assistant_event(tmp_path):
    results = tmp_path / "results.csv"
    init_only_agent = _agent_from_source(tmp_path, f"""
import sys
sys.stdin.read()
print({json.dumps(INIT_EVENT)!r})
print({json.dumps(RESULT_EVENT)!r})
""")

    status = run_rounds(
        reps=1, agent_command=init_only_agent, results_path=results,
        tasks=[TASK], variants=["small-clean-codebase", "small-messy-codebase"], poll_seconds=0.1,
    )

    assert status == QUOTA_STOP_STATUS
    assert _read_rows(results) == []
    assert list((tmp_path / "diffs" / TASK).iterdir()) == []


def test_rounds_stop_on_a_capped_run_that_never_got_an_assistant_event(tmp_path, monkeypatch):
    monkeypatch.setenv("RUNNER_AGENT_TIMEOUT_S", "1")
    results = tmp_path / "results.csv"
    hanging_agent = _agent_from_source(tmp_path, f"""
import sys, time
sys.stdin.read()
print({json.dumps(INIT_EVENT)!r}, flush=True)
time.sleep(120)
""")

    status = run_rounds(
        reps=1, agent_command=hanging_agent, results_path=results,
        tasks=[TASK], variants=["small-clean-codebase"], poll_seconds=0.2,
    )

    assert status == QUOTA_STOP_STATUS
    assert _read_rows(results) == []
    assert list((tmp_path / "diffs" / TASK).iterdir()) == []


def test_rounds_keep_a_capped_run_that_got_assistant_events(tmp_path, monkeypatch):
    monkeypatch.setenv("RUNNER_AGENT_TIMEOUT_S", "1")
    results = tmp_path / "results.csv"
    slow_agent = _agent_from_source(tmp_path, f"""
import sys, time
sys.stdin.read()
print({json.dumps(INIT_EVENT)!r}, flush=True)
print({json.dumps(ASSISTANT_EVENT)!r}, flush=True)
time.sleep(120)
""")

    status = run_rounds(
        reps=1, agent_command=slow_agent, results_path=results,
        tasks=[TASK], variants=["small-clean-codebase"], poll_seconds=0.2,
    )

    assert status == 0
    rows = _read_rows(results)
    assert [(row["capped"], row["cost_usd"]) for row in rows] == [("true", "")]


def test_rounds_keep_a_run_whose_tool_results_quote_the_words_of_a_quota_message(tmp_path):
    results = tmp_path / "results.csv"
    quoted = {"type": "user", "message": {"content": [{"type": "tool_result", "content": "borrow limit reached"}]}}
    agent = _agent_from_source(tmp_path, f"""
import sys
sys.stdin.read()
print({json.dumps(INIT_EVENT)!r})
print({json.dumps(quoted)!r})
print({json.dumps(ASSISTANT_EVENT)!r})
print({json.dumps(RESULT_EVENT)!r})
""")

    status = run_rounds(
        reps=1, agent_command=agent, results_path=results, tasks=[TASK], variants=["small-clean-codebase"], poll_seconds=0.1,
    )

    assert status == 0
    assert len(_read_rows(results)) == 1
