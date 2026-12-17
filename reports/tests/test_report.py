import pytest

from reports.report import (
    DEFAULT_RESULTS_PATH, load_runs, main, per_task_table, report_tables, spread_table, summarize,
)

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
    assert clean.avg_tool_calls == pytest.approx(14)
    assert (clean.cost_count, clean.tool_calls_count) == (2, 2)
    assert (messy.runs, messy.passed, messy.success_rate) == (1, 0, 0.0)
    assert messy.avg_cost == pytest.approx(0.50)


def test_summary_averages_only_recorded_cost_and_tool_calls(tmp_path):
    path = _write_csv(tmp_path, [
        "01-a,clean,1,true,true,true,0.20,12,20.0,false",
        "01-a,clean,2,false,false,true,,,,true",
        "01-a,messy,1,true,true,true,,,,false",
    ])

    summary = summarize(load_runs(path))

    clean, messy = summary["clean"], summary["messy"]
    assert (clean.avg_cost, clean.cost_count) == (pytest.approx(0.20), 1)
    assert (clean.avg_tool_calls, clean.tool_calls_count) == (pytest.approx(11), 1)
    assert (messy.avg_cost, messy.cost_count) == (None, 0)
    assert (messy.avg_tool_calls, messy.tool_calls_count) == (None, 0)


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
        "| All tasks | 67% (2/3) | 33% (1/3) |\n"
    )


def test_report_writes_chart_and_table_even_with_no_cost_or_tool_calls(tmp_path):
    pytest.importorskip("matplotlib")
    results = _write_csv(tmp_path, [
        "01-a,clean,1,true,true,true,,,,false",
        "01-a,messy,1,false,false,true,,,,false",
    ])
    chart, table = tmp_path / "out" / "chart.png", tmp_path / "out" / "table.md"

    main(["--results", str(results), "--chart", str(chart), "--table", str(table)])

    assert chart.read_bytes().startswith(b"\x89PNG")
    assert table.read_text().startswith("## Success rate\n\n| Task | Clean | Messy |")


def test_report_stops_when_the_results_have_no_runs(tmp_path):
    results = _write_csv(tmp_path, [])

    with pytest.raises(SystemExit, match="No runs"):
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

    # The runner appends to this file, so later experiments add rows.
    assert len(runs) >= 30
    assert summary["clean"].runs + summary["messy"].runs == len(runs)


NEW_HEADER = (
    HEADER.strip()
    + ",input_tokens,output_tokens,cache_read_tokens,cache_write_tokens"
    + ",files_read,files_changed,lines_added,lines_removed\n"
)


def test_summary_averages_input_tokens_files_read_and_diff_size(tmp_path):
    path = tmp_path / "results.csv"
    path.write_text(
        NEW_HEADER
        + "01-a,clean,1,true,true,true,0.10,10,20.0,false,400,50,300,20,2,1,3,1\n"
        + "01-a,clean,2,true,true,true,0.20,12,20.0,false,600,50,300,20,4,2,10,2\n"
        + "01-a,messy,1,false,false,true,,,,true,,,,,,1,5,1\n"
    )

    summary = summarize(load_runs(path))

    clean, messy = summary["clean"], summary["messy"]
    assert (clean.avg_input_tokens, clean.input_tokens_count) == (pytest.approx(500), 2)
    assert (clean.avg_files_read, clean.files_read_count) == (pytest.approx(3), 2)
    assert (clean.avg_diff_size, clean.diff_size_count) == (pytest.approx(8), 2)
    assert (messy.avg_input_tokens, messy.input_tokens_count) == (None, 0)
    assert (messy.avg_files_read, messy.files_read_count) == (None, 0)
    assert (messy.avg_diff_size, messy.diff_size_count) == (pytest.approx(6), 1)


def test_summary_gives_no_new_averages_for_rows_from_before_the_new_columns(tmp_path):
    path = _write_csv(tmp_path, ["01-a,clean,1,true,true,true,0.10,10,20.0,false"])

    clean = summarize(load_runs(path))["clean"]

    assert (clean.avg_input_tokens, clean.input_tokens_count) == (None, 0)
    assert (clean.avg_files_read, clean.files_read_count) == (None, 0)
    assert (clean.avg_diff_size, clean.diff_size_count) == (None, 0)


def test_spread_table_shows_mean_range_and_sample_stdev_per_task_and_variant(tmp_path):
    path = _write_csv(tmp_path, [
        "01-a,clean,1,true,true,true,0.10,10,20.0,false",
        "01-a,clean,2,true,true,true,0.30,20,20.0,false",
        "01-a,messy,1,false,false,true,0.50,40,90.0,false",
        "01-a,messy,2,false,false,true,,,,true",
        "02-b,clean,1,true,true,true,,,,true",
        "02-b,messy,1,true,true,true,0.20,10,20.0,false",
    ])

    table = spread_table(load_runs(path), "cost_usd", decimals=3)

    assert table == (
        "| Task | Clean | Messy |\n"
        "| --- | --- | --- |\n"
        "| 01-a | 0.200 ± 0.141 (0.100 to 0.300, n=2) | 0.500 ± n/a (0.500 to 0.500, n=1) |\n"
        "| 02-b | n/a | 0.200 ± n/a (0.200 to 0.200, n=1) |\n"
        "| All tasks | 0.200 ± 0.141 (0.100 to 0.300, n=2) | 0.350 ± 0.212 (0.200 to 0.500, n=2) |\n"
    )


def test_spread_table_of_tool_calls_uses_one_decimal(tmp_path):
    path = _write_csv(tmp_path, [
        "01-a,clean,1,true,true,true,0.10,10,20.0,false",
        "01-a,clean,2,true,true,true,0.30,13,20.0,false",
        "01-a,clean,3,true,true,true,0.30,16,20.0,false",
    ])

    table = spread_table(load_runs(path), "tool_calls", decimals=1)

    assert "| 01-a | 12.0 ± 3.0 (9.0 to 15.0, n=3) |" in table


def test_report_table_file_holds_success_cost_and_tool_calls_tables(tmp_path):
    pytest.importorskip("matplotlib")
    results = _write_csv(tmp_path, [
        "01-a,clean,1,true,true,true,0.10,10,20.0,false",
        "01-a,clean,2,true,true,true,0.30,20,20.0,false",
        "01-a,messy,1,false,false,true,0.50,40,90.0,false",
    ])
    table = tmp_path / "table.md"

    main(["--results", str(results), "--chart", str(tmp_path / "chart.png"), "--table", str(table)])

    text = table.read_text()
    assert "## Success rate\n\n| Task | Clean | Messy |\n| --- | --- | --- |\n| 01-a | 100% (2/2) | 0% (0/1) |" in text
    assert "## Cost per run in USD" in text
    assert "| 01-a | 0.200 ± 0.141 (0.100 to 0.300, n=2) | 0.500 ± n/a (0.500 to 0.500, n=1) |" in text
    assert "## Tool calls per run" in text
    assert "| 01-a | 14.0 ± 7.1 (9.0 to 19.0, n=2) | 39.0 ± n/a (39.0 to 39.0, n=1) |" in text


def test_report_draws_the_chart_from_rows_with_the_new_columns(tmp_path):
    pytest.importorskip("matplotlib")
    results = tmp_path / "results.csv"
    results.write_text(
        NEW_HEADER
        + "01-a,clean,1,true,true,true,0.10,10,20.0,false,999700,50,300,20,2,1,3,1\n"
        + "01-a,messy,1,false,false,true,0.20,12,20.0,false,1500,50,300,20,4,2,10,2\n"
    )
    chart = tmp_path / "chart.png"

    main(["--results", str(results), "--chart", str(chart), "--table", str(tmp_path / "t.md")])

    assert chart.read_bytes().startswith(b"\x89PNG")


SEARCHES_HEADER = (
    HEADER.strip()
    + ",input_tokens,output_tokens,cache_read_tokens,cache_write_tokens"
    + ",files_read,searches,files_changed,lines_added,lines_removed\n"
)


def test_report_tables_show_searches_next_to_files_read(tmp_path):
    results = tmp_path / "results.csv"
    results.write_text(
        SEARCHES_HEADER
        + "01-a,clean,1,true,true,true,0.10,10,20.0,false,400,50,300,20,6,3,1,3,1\n"
        + "01-a,messy,1,true,true,true,0.20,12,20.0,false,600,50,300,20,8,5,2,10,2\n"
    )

    text = report_tables(load_runs(results))

    assert "## Files read per run\n\n| Task | Clean | Messy |\n| --- | --- | --- |\n| 01-a | 6.0 ± n/a (6.0 to 6.0" in text
    assert "## Searches per run\n\n| Task | Clean | Messy |\n| --- | --- | --- |\n| 01-a | 3.0 ± n/a (3.0 to 3.0" in text
    assert text.index("## Files read per run") < text.index("## Searches per run")
    assert "commit 8c8ce30" not in text


def test_report_tables_say_when_one_file_mixes_the_old_and_new_files_read_count(tmp_path):
    results = tmp_path / "results.csv"
    results.write_text(
        SEARCHES_HEADER
        # Written before commit 8c8ce30: files_read counted only Read calls, and searches did not exist.
        + "01-a,clean,1,true,true,true,0.10,10,20.0,false,400,50,300,20,2,,1,3,1\n"
        + "01-a,clean,2,true,true,true,0.10,10,20.0,false,400,50,300,20,6,3,1,3,1\n"
    )

    text = report_tables(load_runs(results))

    assert "1 of the 2 runs with files_read use the old count" in text
    assert "commit 8c8ce30" in text


def test_report_tables_say_when_every_files_read_value_uses_the_old_count(tmp_path):
    path = _write_csv(tmp_path, [])
    path.write_text(NEW_HEADER + "01-a,clean,1,true,true,true,0.10,10,20.0,false,400,50,300,20,2,1,3,1\n")

    text = report_tables(load_runs(path))

    assert "All 1 runs with files_read use the old count" in text


@pytest.mark.parametrize("name, label, color_key", [
    ("clean", "Clean", "clean"),
    ("messy", "Messy", "messy"),
    ("large-clean-codebase", "Clean", "clean"),
    ("large-messy-codebase", "Messy", "messy"),
])
def test_old_and_new_variant_names_get_the_same_label_and_color(name, label, color_key):
    from reports.report import VARIANT_COLORS, _kind, _label

    assert _label(name) == label
    assert _kind(name) == color_key in VARIANT_COLORS
