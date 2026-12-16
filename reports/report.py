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

# Bar colors: categorical slots 1 and 2 of the dataviz reference palette.
# Text never uses these.
VARIANT_COLORS = {"clean": "#257de0", "messy": "#f47230"}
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
    avg_turns: float | None
    turns_count: int
    capped: int
    avg_input_tokens: float | None
    input_tokens_count: int
    avg_files_read: float | None
    files_read_count: int
    avg_diff_size: float | None
    diff_size_count: int

    @property
    def success_rate(self) -> float:
        return self.passed / self.runs


def load_runs(path: Path) -> list[dict]:
    with Path(path).open(newline="") as file:
        return list(csv.DictReader(file))


def summarize(runs: list[dict]) -> dict[str, VariantSummary]:
    return {
        variant: _summarize_variant([run for run in runs if run["variant"] == variant])
        for variant in _variants(runs)
    }


def _summarize_variant(runs: list[dict]) -> VariantSummary:
    costs = _numbers(runs, "cost_usd")
    turns = _numbers(runs, "turns")
    input_tokens = _numbers(runs, "input_tokens")
    files_read = _numbers(runs, "files_read")
    diff_sizes = _diff_sizes(runs)
    return VariantSummary(
        runs=len(runs),
        passed=sum(_is_true(run["passed"]) for run in runs),
        avg_cost=_mean(costs),
        cost_count=len(costs),
        avg_turns=_mean(turns),
        turns_count=len(turns),
        capped=sum(_is_true(run["capped"]) for run in runs),
        avg_input_tokens=_mean(input_tokens),
        input_tokens_count=len(input_tokens),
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
    """The per-task markdown report: success rate, then the spread of cost, turns, files read and searches."""
    sections = [
        ("Success rate", per_task_table(runs)),
        ("Cost per run in USD", spread_table(runs, "cost_usd", decimals=3)),
        ("Turns per run", spread_table(runs, "turns", decimals=1)),
        ("Files read per run", spread_table(runs, "files_read", decimals=1)),
        ("Searches per run", spread_table(runs, "searches", decimals=1)),
    ]
    note = (
        "Cost, turn, files read and search cells show the mean ± the sample standard deviation, then"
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
    """One 4:5 PNG with six panels in two rows.

    The top row has success rate, average cost and average turns. The bottom row has
    average input tokens, average files read and average diff size.
    """
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    summary = summarize(runs)
    variants = list(summary)
    colors = {variant: VARIANT_COLORS.get(_kind(variant), OTHER_VARIANT_COLOR) for variant in variants}
    task_count = len({run["task"] for run in runs})
    # Title, hint, value, n, smaller detail under n (None for no detail), value label,
    # fixed top of the value axis (None to fit the data).
    panels = [
        ("Success rate", "higher is better",
         lambda s: s.success_rate, lambda s: s.runs, lambda s: f"{s.capped} capped",
         lambda v: f"{v:.0%}", 1.0),
        ("Average cost", "per run, lower is better",
         lambda s: s.avg_cost, lambda s: s.cost_count, None, lambda v: f"${v:.2f}", None),
        ("Average turns", "per run, lower is better",
         lambda s: s.avg_turns, lambda s: s.turns_count, None, lambda v: f"{v:.1f}", None),
        ("Input tokens", "per run, lower is better",
         lambda s: s.avg_input_tokens, lambda s: s.input_tokens_count, None, _format_tokens, None),
        ("Files read", "per run",
         lambda s: s.avg_files_read, lambda s: s.files_read_count, None, lambda v: f"{v:.1f}", None),
        ("Diff size", "lines changed per run",
         lambda s: s.avg_diff_size, lambda s: s.diff_size_count, None, lambda v: f"{v:.0f}", None),
    ]

    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with plt.rc_context({"font.family": "DejaVu Sans", "text.color": TEXT_PRIMARY}):
        figure = _draw_figure(plt, summary, variants, colors, task_count, panels)
        figure.savefig(path, facecolor="white")
    plt.close(figure)


def _draw_figure(plt, summary, variants, colors, task_count, panels):
    figure, axes = plt.subplots(2, 3, figsize=(9, 11.25), dpi=150)
    figure.subplots_adjust(left=0.04, right=0.96, top=0.79, bottom=0.17, wspace=0.25, hspace=0.75)
    figure.text(0.04, 0.96, "Clean code vs messy code", fontsize=26, weight="bold")
    figure.text(
        0.04, 0.935,
        f"Same coding agent, same {task_count} tasks, two versions\nof one app with identical behavior",
        fontsize=16, color=TEXT_SECONDARY, va="top",
    )
    for axis, (title, hint, value_of, count_of, detail_of, format_value, fixed_top) in zip(axes.flat, panels):
        values = [value_of(summary[variant]) for variant in variants]
        counts = [count_of(summary[variant]) for variant in variants]
        _draw_panel(axis, variants, values, counts, colors, format_value, fixed_top)
        if detail_of:
            for position, variant in enumerate(variants):
                # A fixed offset in points keeps the detail clear of the two-line tick label.
                axis.annotate(detail_of(summary[variant]), xy=(position, 0), xycoords=axis.get_xaxis_transform(),
                              xytext=(0, -48), textcoords="offset points",
                              ha="center", va="top", fontsize=12, color=TEXT_SECONDARY)
        axis.set_title(f"{title}\n", fontsize=17, weight="bold", loc="left")
        axis.text(0, 1.02, hint, transform=axis.transAxes, fontsize=13, color=TEXT_SECONDARY)
    figure.text(
        0.04, 0.012,
        "n = runs counted. Capped = runs stopped at 40 model responses or 15 minutes.\n"
        "A run succeeds when the hidden tests and the visible tests pass and the agent\n"
        "stays within its caps. Each average counts only the runs that recorded it, so a\n"
        "run killed at the time cap drops out of cost, turns, tokens and files read.\n"
        "Input tokens include cache reads and writes. Diff size is lines added plus removed.\n"
        "Cost is an API price estimate.",
        fontsize=11, color=TEXT_SECONDARY,
    )
    return figure


def _format_tokens(value: float) -> str:
    # Compare the rounded value, so 999,700 prints as 1.00M and not as 1000k.
    if round(value / 1000) >= 1000:
        return f"{value / 1_000_000:.2f}M"
    if round(value) >= 1000:
        return f"{value / 1000:.0f}k"
    return f"{value:.0f}"


def _draw_panel(axis, variants, values, counts, colors, format_value, fixed_top) -> None:
    """Bars from zero, one per variant, with the value on top and n under the name."""
    positions = range(len(variants))
    recorded = [value for value in values if value is not None]
    top = fixed_top or max(recorded, default=0) or 1
    axis.set_ylim(0, top * 1.3)
    for position, variant, value in zip(positions, variants, values):
        if value is None:
            axis.text(position, top * 0.05, "n/a", ha="center", fontsize=18, color=TEXT_SECONDARY)
            continue
        axis.bar(position, value, width=0.6, color=colors[variant])
        axis.text(position, value + top * 0.02, format_value(value), ha="center", va="bottom",
                  fontsize=18, weight="bold")
    axis.set_xticks(list(positions))
    axis.set_xticklabels(
        [f"{_label(variant)}\nn={count}" for variant, count in zip(variants, counts)], fontsize=15,
    )
    axis.set_xlim(-0.6, len(variants) - 0.4)
    axis.tick_params(axis="x", length=0, colors=TEXT_PRIMARY)
    axis.set_yticks([])
    for side in ("top", "right", "left"):
        axis.spines[side].set_visible(False)
    axis.spines["bottom"].set_color(AXIS_LINE_COLOR)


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
