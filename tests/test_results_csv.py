import csv

from harness.run import DO_NOTHING_AGENT, REFERENCE_AGENT, run_experiment

TASK = "01-bulk-discount"
# Written out here, not imported, so a change to the CSV layout fails this test.
COLUMNS = [
    "task", "variant", "rep", "passed", "hidden_passed", "visible_passed",
    "cost_usd", "turns", "duration_s", "capped",
]


def _read_rows(path):
    with path.open(newline="") as file:
        return list(csv.DictReader(file))


def test_experiment_writes_one_row_per_rep(tmp_path):
    results = tmp_path / "results.csv"

    run_experiment([TASK], ["clean"], reps=2, agent_command=REFERENCE_AGENT, results_path=results)

    with results.open(newline="") as file:
        assert next(csv.reader(file)) == COLUMNS
    rows = _read_rows(results)
    assert [row["rep"] for row in rows] == ["1", "2"]
    assert rows[0] == {
        "task": TASK, "variant": "clean", "rep": "1",
        "passed": "true", "hidden_passed": "true", "visible_passed": "true",
        "cost_usd": "", "turns": "", "duration_s": "", "capped": "false",
    }


def test_experiment_appends_to_existing_results(tmp_path):
    results = tmp_path / "results.csv"

    run_experiment([TASK], ["clean"], reps=1, agent_command=REFERENCE_AGENT, results_path=results)
    run_experiment([TASK], ["clean"], reps=1, agent_command=DO_NOTHING_AGENT, results_path=results)

    assert [row["passed"] for row in _read_rows(results)] == ["true", "false"]
