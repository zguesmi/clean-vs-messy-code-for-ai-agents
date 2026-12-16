import csv
import shutil
import subprocess
import sys

from functools import partial

from runner.run import (
    DO_NOTHING_AGENT, REFERENCE_AGENT, REPO_ROOT, VARIANTS_DIR, run_experiment as _run_experiment,
)

SMALL_TASKS_DIR = REPO_ROOT / "tasks" / "small"
run_experiment = partial(_run_experiment, tasks_dir=SMALL_TASKS_DIR)

TASK = "01-bulk-discount"
# Written out here, not imported, so a change to the CSV layout fails this test.
COLUMNS = [
    "task", "variant", "rep", "passed", "hidden_passed", "visible_passed",
    "cost_usd", "turns", "duration_s", "capped",
    "input_tokens", "output_tokens", "cache_read_tokens", "cache_write_tokens",
    "files_read", "searches", "files_changed", "lines_added", "lines_removed",
]


def _read_rows(path):
    with path.open(newline="") as file:
        return list(csv.DictReader(file))


def test_experiment_writes_one_row_per_rep(tmp_path):
    results = tmp_path / "results.csv"

    run_experiment([TASK], ["small-clean-codebase"], reps=2, agent_command=REFERENCE_AGENT, results_path=results)

    with results.open(newline="") as file:
        assert next(csv.reader(file)) == COLUMNS
    rows = _read_rows(results)
    assert [row["rep"] for row in rows] == ["1", "2"]
    assert rows[0] == {
        "task": TASK, "variant": "small-clean-codebase", "rep": "1",
        "passed": "true", "hidden_passed": "true", "visible_passed": "true",
        "cost_usd": "", "turns": "", "duration_s": "", "capped": "false",
        "input_tokens": "", "output_tokens": "", "cache_read_tokens": "", "cache_write_tokens": "",
        "files_read": "", "searches": "", "files_changed": rows[0]["files_changed"],
        "lines_added": rows[0]["lines_added"], "lines_removed": rows[0]["lines_removed"],
    }
    assert int(rows[0]["files_changed"]) > 0
    assert int(rows[0]["lines_added"]) > 0


def test_experiment_appends_to_existing_results(tmp_path):
    results = tmp_path / "results.csv"

    run_experiment([TASK], ["small-clean-codebase"], reps=1, agent_command=REFERENCE_AGENT, results_path=results)
    run_experiment([TASK], ["small-clean-codebase"], reps=1, agent_command=DO_NOTHING_AGENT, results_path=results)

    assert [row["passed"] for row in _read_rows(results)] == ["true", "false"]


def test_experiment_saves_the_raw_agent_stdout_next_to_each_diff(tmp_path):
    results = tmp_path / "results.csv"
    diffs = tmp_path / "diffs"
    agent = [sys.executable, "-c", "import sys; sys.stdin.read(); print('{\"type\": \"result\", \"num_turns\": 3}')"]

    run_experiment([TASK], ["small-clean-codebase"], reps=1, agent_command=agent, results_path=results, diffs_dir=diffs)
    run_experiment([TASK], ["small-messy-codebase"], reps=1, agent_command=DO_NOTHING_AGENT, results_path=results, diffs_dir=diffs)

    assert (diffs / TASK / "small-clean-codebase-rep1.jsonl").read_text() == '{"type": "result", "num_turns": 3}\n'
    assert (diffs / TASK / "small-messy-codebase-rep1.jsonl").exists()


def test_experiment_saves_each_run_diff_named_by_task_variant_and_rep(tmp_path):
    results = tmp_path / "results.csv"
    diffs = tmp_path / "diffs"

    run_experiment([TASK], ["small-clean-codebase"], reps=1, agent_command=REFERENCE_AGENT, results_path=results, diffs_dir=diffs)
    run_experiment([TASK], ["small-messy-codebase"], reps=1, agent_command=DO_NOTHING_AGENT, results_path=results, diffs_dir=diffs)

    reference_diff = (diffs / TASK / "small-clean-codebase-rep1.diff").read_text()
    assert reference_diff.startswith("--- a/invoicing/")
    assert (diffs / TASK / "small-messy-codebase-rep1.diff").read_text() == ""
    idle_row = _read_rows(results)[1]
    assert (idle_row["files_changed"], idle_row["lines_added"], idle_row["lines_removed"]) == ("0", "0", "0")


def test_diffs_go_next_to_the_results_file_by_default(tmp_path):
    results = tmp_path / "out" / "results.csv"

    run_experiment([TASK], ["small-clean-codebase"], reps=1, agent_command=REFERENCE_AGENT, results_path=results)

    assert (tmp_path / "out" / "diffs" / TASK / "small-clean-codebase-rep1.diff").read_text() != ""


def test_new_rows_extend_a_results_file_written_before_the_new_columns(tmp_path):
    results = tmp_path / "results.csv"
    old_columns = COLUMNS[:10]
    results.write_text(",".join(old_columns) + "\n" + f"{TASK},clean,1,true,true,true,0.05,11,18.8,false\n")

    run_experiment([TASK], ["small-clean-codebase"], reps=1, agent_command=REFERENCE_AGENT, results_path=results)

    with results.open(newline="") as file:
        assert next(csv.reader(file)) == COLUMNS
    old_row, new_row = _read_rows(results)
    assert (old_row["cost_usd"], old_row["turns"], old_row["input_tokens"], old_row["files_changed"]) == (
        "0.05", "11", "", "",
    )
    assert int(new_row["files_changed"]) > 0


def test_a_second_experiment_continues_the_rep_numbers_so_no_diff_is_replaced(tmp_path):
    results = tmp_path / "results.csv"

    run_experiment([TASK], ["small-clean-codebase"], reps=1, agent_command=REFERENCE_AGENT, results_path=results)
    run_experiment([TASK], ["small-clean-codebase", "small-messy-codebase"], reps=1, agent_command=DO_NOTHING_AGENT, results_path=results)

    rows = _read_rows(results)
    assert [(row["variant"], row["rep"]) for row in rows] == [("small-clean-codebase", "1"), ("small-clean-codebase", "2"), ("small-messy-codebase", "1")]
    assert (tmp_path / "diffs" / TASK / "small-clean-codebase-rep1.diff").read_text() != ""
    assert (tmp_path / "diffs" / TASK / "small-clean-codebase-rep2.diff").read_text() == ""


def test_a_results_file_with_the_old_header_gets_an_empty_searches_column(tmp_path):
    results = tmp_path / "results.csv"
    old_columns = [column for column in COLUMNS if column != "searches"]
    old_values = ["t", "small-clean-codebase", "1", "true", "true", "true", "0.05", "11", "18.8", "false",
                  "10", "5", "3", "2", "4", "1", "2", "3"]
    results.write_text(",".join(old_columns) + "\n" + ",".join(old_values) + "\n")

    run_experiment([TASK], ["small-clean-codebase"], reps=1, agent_command=REFERENCE_AGENT, results_path=results)

    with results.open(newline="") as file:
        assert next(csv.reader(file)) == COLUMNS
    old_row, _ = _read_rows(results)
    assert (old_row["files_read"], old_row["searches"], old_row["files_changed"]) == ("4", "", "1")


def test_experiment_uses_the_variants_and_tasks_dirs_it_is_given(tmp_path):
    variants = tmp_path / "variants-x"
    tasks = tmp_path / "tasks-x"
    shutil.copytree(VARIANTS_DIR / "small-clean-codebase", variants / "big")
    shutil.copytree(SMALL_TASKS_DIR / TASK, tasks / "t1")
    results = tmp_path / "results.csv"

    run_experiment(
        ["t1"], ["big"], reps=1, agent_command=REFERENCE_AGENT, results_path=results,
        variants_dir=variants, tasks_dir=tasks,
    )

    [row] = _read_rows(results)
    assert (row["task"], row["variant"], row["passed"]) == ("t1", "big", "true")


def test_cli_flags_set_the_variants_and_tasks_dirs(tmp_path):
    variants = tmp_path / "variants-x"
    tasks = tmp_path / "tasks-x"
    shutil.copytree(VARIANTS_DIR / "small-clean-codebase", variants / "big")
    shutil.copytree(SMALL_TASKS_DIR / TASK, tasks / "t1")
    results = tmp_path / "results.csv"

    subprocess.run(
        [sys.executable, "-m", "runner.run", "--fake-agent", "reference", "--reps", "1",
         "--variants-dir", str(variants), "--tasks-dir", str(tasks), "--out", str(results)],
        check=True, cwd=REPO_ROOT, capture_output=True,
    )

    [row] = _read_rows(results)
    assert (row["task"], row["variant"], row["passed"]) == ("t1", "big", "true")
