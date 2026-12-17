"""Read the results CSV and report Clean vs Messy: one chart and per-task tables.

Usage: python3 -m reports.report [--results PATH] [--chart PATH] [--table PATH]

The chart needs matplotlib: python3 -m pip install --user -r reports/requirements.txt
"""

import argparse
import csv
import statistics
import sys
from dataclasses import dataclass
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
RESULTS_DIR = REPO_ROOT / "results"
REPORTS_DIR = REPO_ROOT / "reports"
DEFAULT_RESULTS_PATH = RESULTS_DIR / "large" / "results.csv"
DEFAULT_CHART_PATH = REPORTS_DIR / "large" / "overall-averages.png"
DEFAULT_TABLE_PATH = REPORTS_DIR / "large" / "per_task.md"

# Bar colors, the same as in tokens_and_tool_calls_by_task_chart.py.
# Text never uses these.
VARIANT_COLORS = {"clean": "#c6a065", "messy": "#42bbcc"}
# Old results name the variants "clean" and "messy". New ones name them
# "large-clean-codebase" and so on, so the kind is found inside the name.
OTHER_VARIANT_COLOR = "#999999"
TEXT_PRIMARY = "#191919"
TEXT_SECONDARY = "#666666"
AXIS_LINE_COLOR = "#cccccc"


@dataclass(frozen=True)
class VariantSummary:
    runs: int
    passed: int
    avg_cost: float | None
    cost_count: int
    avg_tool_calls: float | None
    tool_calls_count: int
    capped: int
    avg_input_tokens: float | None
    input_tokens_count: int
    avg_tokens: float | None
    avg_files_read: float | None
    files_read_count: int
    avg_diff_size: float | None
    diff_size_count: int

    @property
    def success_rate(self) -> float:
        return self.passed / self.runs


def load_runs(path: Path) -> list[dict]:
    """The rows of the results CSV, each with a tool_calls value added.

    The turns column counts the tool calls plus 1 for the final answer.
    """
    with Path(path).open(newline="") as file:
        runs = list(csv.DictReader(file))
    for run in runs:
        run["tool_calls"] = str(int(run["turns"]) - 1) if _has_value(run, "turns") else ""
    return runs


def summarize(runs: list[dict]) -> dict[str, VariantSummary]:
    return {
        variant: _summarize_variant([run for run in runs if run["variant"] == variant])
        for variant in _variants(runs)
    }


def _summarize_variant(runs: list[dict]) -> VariantSummary:
    costs = _numbers(runs, "cost_usd")
    tool_calls = _numbers(runs, "tool_calls")
    input_tokens = _numbers(runs, "input_tokens")
    files_read = _numbers(runs, "files_read")
    diff_sizes = _diff_sizes(runs)
    return VariantSummary(
        runs=len(runs),
        passed=sum(_is_true(run["passed"]) for run in runs),
        avg_cost=_mean(costs),
        cost_count=len(costs),
        avg_tool_calls=_mean(tool_calls),
        tool_calls_count=len(tool_calls),
        capped=sum(_is_true(run["capped"]) for run in runs),
        avg_input_tokens=_mean(input_tokens),
        input_tokens_count=len(input_tokens),
        avg_tokens=_mean(_total_tokens(runs)),
        avg_files_read=_mean(files_read),
        files_read_count=len(files_read),
        avg_diff_size=_mean(diff_sizes),
        diff_size_count=len(diff_sizes),
    )


def _variants(runs: list[dict]) -> list[str]:
    return sorted({run["variant"] for run in runs})


def _numbers(runs: list[dict], column: str) -> list[float]:
    """The column's values, skipping the empty ones a fake agent or a timeout leaves.

    Rows from before a column existed have no value for it, so they are skipped too.
    """
    return [float(run[column]) for run in runs if _has_value(run, column)]


def _total_tokens(runs: list[dict]) -> list[float]:
    """Input tokens, with cache, plus output tokens, for each run that recorded both."""
    return [
        float(run["input_tokens"]) + float(run["output_tokens"])
        for run in runs
        if _has_value(run, "input_tokens") and _has_value(run, "output_tokens")
    ]


def _diff_sizes(runs: list[dict]) -> list[float]:
    """Lines added plus lines removed, for each run that recorded both."""
    return [
        float(run["lines_added"]) + float(run["lines_removed"])
        for run in runs
        if _has_value(run, "lines_added") and _has_value(run, "lines_removed")
    ]


def _has_value(run: dict, column: str) -> bool:
    return bool((run.get(column) or "").strip())


def _mean(values: list[float]) -> float | None:
    return sum(values) / len(values) if values else None


def _is_true(value: str) -> bool:
    return value.strip().lower() == "true"


def per_task_table(runs: list[dict]) -> str:
    """A markdown table of success rate per task per variant, with an all-tasks row."""
    return _task_table(runs, lambda variant_runs: _success_cell(_summarize_variant(variant_runs)))


def spread_table(runs: list[dict], column: str, decimals: int) -> str:
    """A markdown table of one number column per task per variant, with an all-tasks row.

    Each cell is the mean ± the sample standard deviation, then min to max and the
    number of runs that recorded the column. Empty cells are left out.
    """
    return _task_table(runs, lambda variant_runs: _spread_cell(_numbers(variant_runs, column), decimals))


def report_tables(runs: list[dict]) -> str:
    """The per-task markdown report: success rate, then the spread of cost, tool calls, files read and searches."""
    sections = [
        ("Success rate", per_task_table(runs)),
        ("Cost per run in USD", spread_table(runs, "cost_usd", decimals=3)),
        ("Tool calls per run", spread_table(runs, "tool_calls", decimals=1)),
        ("Files read per run", spread_table(runs, "files_read", decimals=1)),
        ("Searches per run", spread_table(runs, "searches", decimals=1)),
    ]
    note = (
        "Cost, tool call, files read and search cells show the mean ± the sample standard deviation, then"
        " min to max and n, the number of runs that recorded the value.\n"
    )
    mixed_note = _mixed_files_read_note(runs)
    if mixed_note:
        note += "\n" + mixed_note
    return "\n".join(f"## {title}\n\n{table}" for title, table in sections) + "\n" + note


def _mixed_files_read_note(runs: list[dict]) -> str | None:
    """A warning when some or all runs use the old files_read count.

    Commit 8c8ce30 changed files_read from Read calls only to Read, Grep and Bash
    reads, and added the searches column in the same commit. So a run with
    files_read and no searches used the old count.
    """
    with_files_read = [run for run in runs if _has_value(run, "files_read")]
    old = sum(not _has_value(run, "searches") for run in with_files_read)
    if old == 0:
        return None
    if old == len(with_files_read):
        return (
            f"Warning: All {old} runs with files_read use the old count."
            " Runs before commit 8c8ce30 counted only Read calls, so their files_read is lower"
            " than in later results.\n"
        )
    return (
        f"Warning: {old} of the {len(with_files_read)} runs with files_read use the old count."
        " Runs before commit 8c8ce30 counted only Read calls, so their files_read is lower."
        " Do not compare files_read across the two groups.\n"
    )


def _task_table(runs: list[dict], cell_of) -> str:
    variants = _variants(runs)
    lines = [
        "| Task | " + " | ".join(_label(variant) for variant in variants) + " |",
        "| --- |" + " --- |" * len(variants),
    ]
    tasks = sorted({run["task"] for run in runs})
    for task in tasks:
        task_runs = [run for run in runs if run["task"] == task]
        lines.append(_table_row(task, task_runs, variants, cell_of))
    lines.append(_table_row("All tasks", runs, variants, cell_of))
    return "\n".join(lines) + "\n"


def _table_row(name: str, runs: list[dict], variants: list[str], cell_of) -> str:
    cells = [cell_of([run for run in runs if run["variant"] == variant]) for variant in variants]
    return f"| {name} | " + " | ".join(cells) + " |"


def _success_cell(summary: VariantSummary) -> str:
    if summary.runs == 0:
        return "n/a"
    return f"{summary.success_rate:.0%} ({summary.passed}/{summary.runs})"


def _spread_cell(values: list[float], decimals: int) -> str:
    if not values:
        return "n/a"
    stdev = f"{statistics.stdev(values):.{decimals}f}" if len(values) >= 2 else "n/a"
    return (
        f"{statistics.mean(values):.{decimals}f} ± {stdev} ({min(values):.{decimals}f} to {max(values):.{decimals}f},"
        f" n={len(values)})"
    )


def _kind(variant: str) -> str | None:
    """"clean" or "messy" if the variant name contains it, else None."""
    return next((kind for kind in VARIANT_COLORS if kind in variant), None)


def _label(variant: str) -> str:
    kind = _kind(variant)
    return kind.capitalize() if kind else variant.capitalize()


def write_chart(runs: list[dict], path: Path) -> None:
    """One PNG with a pair of bars per metric, in two rows of three.

    The metrics have different units, so each pair is scaled to its own tallest bar.
    Success rate is scaled to 100%.
    """
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    summary = summarize(runs)
    # Name, value, value label, fixed top of the scale (None to fit the data).
    metrics = [
        ("Tokens", lambda s: s.avg_tokens, _format_tokens, None),
        ("Cost", lambda s: s.avg_cost, lambda v: f"${v:.2f}", None),
        ("Tool calls", lambda s: s.avg_tool_calls, lambda v: f"{v:.1f}", None),
        ("Diff size", lambda s: s.avg_diff_size, lambda v: f"{v:.0f} lines", None),
        ("Files read", lambda s: s.avg_files_read, lambda v: f"{v:.1f}", None),
        ("Success rate", lambda s: s.success_rate, lambda v: f"{v:.0%}", 1.0),
    ]

    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with plt.rc_context({"font.family": "DejaVu Sans", "text.color": TEXT_PRIMARY}):
        figure = _draw_figure(plt, summary, metrics)
        figure.savefig(path, dpi=150, facecolor="white")
    plt.close(figure)


def _draw_figure(plt, summary, metrics):
    figure, axes = plt.subplots(2, 3, figsize=(10.5, 10))
    figure.subplots_adjust(left=0.04, right=0.96, top=0.9, bottom=0.2, wspace=0.15, hspace=0.22)
    for axis, metric in zip(axes.flat, metrics):
        _draw_metric(axis, summary, *metric)
    handles, labels = axes.flat[0].get_legend_handles_labels()
    figure.legend(handles, labels, loc="upper left", bbox_to_anchor=(0.028, 0.145),
                  ncol=1, frameon=False, fontsize=13)
    figure.text(0.04, 0.95, "Average metrics per run", fontsize=18, weight="bold")
    figure.text(
        0.04, 0.025,
        "- Each pair of bars has its own scale.\n"
        "- Cost is an API price estimate.",
        fontsize=10.5, linespacing=1.5, color=TEXT_SECONDARY,
    )
    return figure


def _draw_metric(axis, summary, name, value_of, format_value, fixed_top) -> None:
    """One pair of bars from zero, with the value on top and the metric name below."""
    values = [value_of(variant_summary) for variant_summary in summary.values()]
    top = fixed_top or max((value for value in values if value is not None), default=0) or 1
    for position, (variant, value) in enumerate(zip(summary, values)):
        height = 0 if value is None else value / top
        color = VARIANT_COLORS.get(_kind(variant), OTHER_VARIANT_COLOR)
        axis.bar(position, height, 0.94, color=color, label=f"{_label(variant)} codebase")
        axis.text(position, height + 0.015, "n/a" if value is None else format_value(value),
                  ha="center", va="bottom", fontsize=13)
    axis.text((len(summary) - 1) / 2, -0.035, name, ha="center", va="top", fontsize=14, weight="bold")
    axis.axhline(0, color=AXIS_LINE_COLOR, lw=1)
    axis.set_xlim(-0.8, len(summary) - 0.2)
    axis.set_ylim(0, 1.08)
    axis.axis("off")


def _format_tokens(value: float) -> str:
    # Compare the rounded value, so 999,700 prints as 1.00M and not as 1000k.
    if round(value / 1000) >= 1000:
        return f"{value / 1_000_000:.2f}M"
    if round(value) >= 1000:
        return f"{value / 1000:.0f}k"
    return f"{value:.0f}"


def _warn_if_task_sets_differ(runs: list[dict]) -> None:
    """The chart says every variant got the same tasks. Warn when the CSV disagrees."""
    task_sets = {
        variant: {run["task"] for run in runs if run["variant"] == variant}
        for variant in _variants(runs)
    }
    if len({frozenset(tasks) for tasks in task_sets.values()}) > 1:
        print("Warning: the variants do not have the same tasks, so the chart compares"
              " different work. See the per-task table.", file=sys.stderr)


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--results", type=Path, default=DEFAULT_RESULTS_PATH)
    parser.add_argument("--chart", type=Path, default=DEFAULT_CHART_PATH)
    parser.add_argument("--table", type=Path, default=DEFAULT_TABLE_PATH)
    args = parser.parse_args(argv)
    runs = load_runs(args.results)
    if not runs:
        sys.exit(f"No runs in {args.results}")
    _warn_if_task_sets_differ(runs)
    write_chart(runs, args.chart)
    table = report_tables(runs)
    args.table.parent.mkdir(parents=True, exist_ok=True)
    args.table.write_text(table)
    print(table, end="")
    print(f"Chart written to {args.chart}")
    print(f"Table written to {args.table}")


if __name__ == "__main__":
    main()
