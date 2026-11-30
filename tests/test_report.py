import pytest

from harness.report import DEFAULT_RESULTS_PATH, load_runs, main, per_task_table, summarize

HEADER = "task,variant,rep,passed,hidden_passed,visible_passed,cost_usd,turns,duration_s,capped\n"


def _write_csv(tmp_path, rows):
    path = tmp_path / "results.csv"
    path.write_text(HEADER + "".join(row + "\n" for row in rows))
    return path


def test_summary_gives_success_rate_and_averages_per_variant(tmp_path):
    path = _write_csv(tmp_path, [
        "01-a,clean,1,true,true,true,0.10,10,20.0,false",
        "01-a,clean,2,false,false,true,0.30,20,40.0,false",
        "01-a,messy,1,false,false,true,0.50,40,90.0,true",
    ])

    summary = summarize(load_runs(path))

    clean, messy = summary["clean"], summary["messy"]
    assert (clean.runs, clean.passed) == (2, 1)
    assert clean.success_rate == 0.5
    assert clean.avg_cost == pytest.approx(0.20)
    assert clean.avg_turns == pytest.approx(15)
    assert (clean.cost_count, clean.turns_count) == (2, 2)
    assert (messy.runs, messy.passed, messy.success_rate) == (1, 0, 0.0)
    assert messy.avg_cost == pytest.approx(0.50)


def test_summary_averages_only_recorded_cost_and_turns(tmp_path):
    path = _write_csv(tmp_path, [
        "01-a,clean,1,true,true,true,0.20,12,20.0,false",
        "01-a,clean,2,false,false,true,,,,true",
        "01-a,messy,1,true,true,true,,,,false",
    ])

    summary = summarize(load_runs(path))

    clean, messy = summary["clean"], summary["messy"]
    assert (clean.avg_cost, clean.cost_count) == (pytest.approx(0.20), 1)
    assert (clean.avg_turns, clean.turns_count) == (pytest.approx(12), 1)
    assert (messy.avg_cost, messy.cost_count) == (None, 0)
    assert (messy.avg_turns, messy.turns_count) == (None, 0)


def test_summary_counts_capped_runs_per_variant(tmp_path):
    path = _write_csv(tmp_path, [
        "01-a,clean,1,true,true,true,0.20,12,20.0,false",
        "01-a,messy,1,false,false,true,,,,true",
        "01-a,messy,2,false,false,true,0.90,40,300.0,true",
        "01-a,messy,3,true,true,true,0.40,20,60.0,false",
    ])

    summary = summarize(load_runs(path))

    assert summary["clean"].capped == 0
    assert summary["messy"].capped == 2


def test_per_task_table_shows_success_rate_per_task_and_variant(tmp_path):
    path = _write_csv(tmp_path, [
        "01-a,clean,1,true,true,true,,,,false",
        "01-a,clean,2,true,true,true,,,,false",
        "01-a,messy,1,false,false,true,,,,false",
        "01-a,messy,2,true,true,true,,,,false",
        "02-b,clean,1,false,false,false,,,,false",
        "02-b,messy,1,false,false,true,,,,true",
    ])

    table = per_task_table(load_runs(path))

    assert table == (
        "| Task | Clean | Messy |\n"
        "| --- | --- | --- |\n"
        "| 01-a | 100% (2/2) | 50% (1/2) |\n"
        "| 02-b | 0% (0/1) | 0% (0/1) |\n"
        "| All Tasks | 67% (2/3) | 33% (1/3) |\n"
    )


def test_report_writes_chart_and_table_even_with_no_cost_or_turns(tmp_path):
    pytest.importorskip("matplotlib")
    results = _write_csv(tmp_path, [
        "01-a,clean,1,true,true,true,,,,false",
        "01-a,messy,1,false,false,true,,,,false",
    ])
    chart, table = tmp_path / "out" / "chart.png", tmp_path / "out" / "table.md"

    main(["--results", str(results), "--chart", str(chart), "--table", str(table)])

    assert chart.read_bytes().startswith(b"\x89PNG")
    assert table.read_text().startswith("| Task | Clean | Messy |")


def test_report_stops_when_the_results_have_no_runs(tmp_path):
    results = _write_csv(tmp_path, [])

    with pytest.raises(SystemExit, match="No Runs"):
        main(["--results", str(results), "--chart", str(tmp_path / "c.png"), "--table", str(tmp_path / "t.md")])


def test_summary_reads_rows_with_the_token_files_and_diff_columns(tmp_path):
    path = tmp_path / "results.csv"
    path.write_text(
        HEADER.strip()
        + ",input_tokens,output_tokens,cache_read_tokens,cache_write_tokens"
        + ",files_read,files_changed,lines_added,lines_removed\n"
        + "01-a,clean,1,true,true,true,0.10,10,20.0,false,420,50,300,20,2,1,3,1\n"
        + "01-a,messy,1,false,false,true,,,,true,,,,,,1,3,1\n"
    )

    summary = summarize(load_runs(path))

    assert summary["clean"].avg_cost == pytest.approx(0.10)
    assert (summary["messy"].passed, summary["messy"].capped) == (0, 1)


def test_summary_reads_the_published_results_from_before_the_new_columns():
    runs = load_runs(DEFAULT_RESULTS_PATH)

    summary = summarize(runs)

    # The harness appends to this file, so later experiments add rows.
    assert len(runs) >= 30
    assert summary["clean"].runs + summary["messy"].runs == len(runs)
