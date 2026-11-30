"""Check how the harness reads the agent output, caps the agent and hides the Task and variant from it.

The tests use stub agent scripts.

No test here calls a real model.
"""

import json
import sys
import time
from pathlib import Path

from harness.run import REFERENCE_AGENT, VARIANTS_DIR, run_one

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

    row = run_one(TASK, "clean", rep=1, agent_command=agent)

    assert row["passed"] is True
    assert row["cost_usd"] == 0.1234
    assert row["turns"] == 7
    assert row["duration_s"] == 65.432
    assert row["capped"] is False


def test_agent_cannot_learn_the_task_name_or_variant_from_its_environment(tmp_path):
    seen = tmp_path / "seen.json"
    env_dumping_agent = _stub_agent(
        tmp_path,
        f"""
import json, os, pathlib
pathlib.Path({str(seen)!r}).write_text(json.dumps({{"env": dict(os.environ), "cwd": os.getcwd()}}))
""",
    )

    for variant in ("clean", "messy"):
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

    row = run_one(TASK, "clean", rep=1, agent_command=agent)

    assert row["hidden_passed"] is True
    assert row["visible_passed"] is True
    assert row["passed"] is False
    assert row["capped"] is True
    assert row["cost_usd"] == 0.5
    assert row["turns"] == 41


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
    row = run_one(TASK, "clean", rep=1, agent_command=hanging_agent, timeout_s=1)

    assert time.monotonic() - started < 20
    assert row["hidden_passed"] is True
    assert row["passed"] is False
    assert row["capped"] is True
    assert row["cost_usd"] is None
    assert row["turns"] is None
    assert row["duration_s"] is None



def test_run_ends_when_the_agent_exits_even_if_a_child_it_left_holds_its_output(tmp_path):
    agent = _stub_agent(
        tmp_path,
        f"""
import json, subprocess, sys
subprocess.run({REFERENCE_AGENT!r}, check=True)
subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)"])
print(json.dumps({{"subtype": "success", "total_cost_usd": 0.01, "num_turns": 2, "duration_ms": 1000}}))
""",
    )

    started = time.monotonic()
    row = run_one(TASK, "clean", rep=1, agent_command=agent, timeout_s=30)

    assert time.monotonic() - started < 20
    assert row["passed"] is True
    assert row["capped"] is False
    assert row["turns"] == 2
