"""Read the results CSV and report Clean vs Messy: one chart and a per-Task table.

Usage: python3 -m harness.report [--results PATH] [--chart PATH] [--table PATH]

The chart needs matplotlib: python3 -m pip install --user -r requirements-report.txt
"""

import argparse
import csv
import sys
from dataclasses import dataclass
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
RESULTS_DIR = REPO_ROOT / "results"
DEFAULT_RESULTS_PATH = RESULTS_DIR / "results.csv"
DEFAULT_CHART_PATH = RESULTS_DIR / "chart.png"
DEFAULT_TABLE_PATH = RESULTS_DIR / "per_task.md"

# Bar colors: categorical slots 1 and 2 of the dataviz reference palette.
# Text never uses these.
VARIANT_COLORS = {"clean": "#257de0", "messy": "#f47230"}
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
    return VariantSummary(
        runs=len(runs),
        passed=sum(_is_true(run["passed"]) for run in runs),
        avg_cost=_mean(costs),
        cost_count=len(costs),
        avg_turns=_mean(turns),
        turns_count=len(turns),
        capped=sum(_is_true(run["capped"]) for run in runs),
    )


def _variants(runs: list[dict]) -> list[str]:
    return sorted({run["variant"] for run in runs})


def _numbers(runs: list[dict], column: str) -> list[float]:
    """The column's values, skipping the empty ones a fake agent or a timeout leaves."""
    return [float(run[column]) for run in runs if run[column].strip()]


def _mean(values: list[float]) -> float | None:
    return sum(values) / len(values) if values else None


def _is_true(value: str) -> bool:
    return value.strip().lower() == "true"


def per_task_table(runs: list[dict]) -> str:
    """A markdown table of success rate per Task per variant, with an all-Tasks row."""
    variants = _variants(runs)
    lines = [
        "| Task | " + " | ".join(_label(variant) for variant in variants) + " |",
        "| --- |" + " --- |" * len(variants),
    ]
    tasks = sorted({run["task"] for run in runs})
    for task in tasks:
        task_runs = [run for run in runs if run["task"] == task]
        lines.append(_table_row(task, task_runs, variants))
    lines.append(_table_row("All Tasks", runs, variants))
    return "\n".join(lines) + "\n"


def _table_row(name: str, runs: list[dict], variants: list[str]) -> str:
    cells = [
        _success_cell(_summarize_variant([run for run in runs if run["variant"] == variant]))
        for variant in variants
    ]
    return f"| {name} | " + " | ".join(cells) + " |"


def _success_cell(summary: VariantSummary) -> str:
    if summary.runs == 0:
        return "n/a"
    return f"{summary.success_rate:.0%} ({summary.passed}/{summary.runs})"


def _label(variant: str) -> str:
    return variant.capitalize()


def write_chart(runs: list[dict], path: Path) -> None:
    """One square PNG with three panels: success rate, average cost and average turns."""
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    summary = summarize(runs)
    variants = list(summary)
    colors = {variant: VARIANT_COLORS.get(variant, OTHER_VARIANT_COLOR) for variant in variants}
    task_count = len({run["task"] for run in runs})
    # Title, hint, value, n, smaller detail under n (None for no detail), value label,
    # fixed top of the value axis (None to fit the data).
    panels = [
        ("Success rate", "higher is better",
         lambda s: s.success_rate, lambda s: s.runs, lambda s: f"{s.capped} capped",
         lambda v: f"{v:.0%}", 1.0),
        ("Average cost", "per Run, lower is better",
         lambda s: s.avg_cost, lambda s: s.cost_count, None, lambda v: f"${v:.2f}", None),
        ("Average turns", "per Run, lower is better",
         lambda s: s.avg_turns, lambda s: s.turns_count, None, lambda v: f"{v:.1f}", None),
    ]

    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with plt.rc_context({"font.family": "DejaVu Sans", "text.color": TEXT_PRIMARY}):
        figure = _draw_figure(plt, summary, variants, colors, task_count, panels)
        figure.savefig(path, facecolor="white")
    plt.close(figure)


def _draw_figure(plt, summary, variants, colors, task_count, panels):
    figure, axes = plt.subplots(1, 3, figsize=(9, 9), dpi=150)
    figure.subplots_adjust(left=0.04, right=0.96, top=0.74, bottom=0.24, wspace=0.25)
    figure.text(0.04, 0.95, "Clean code vs messy code", fontsize=26, weight="bold")
    figure.text(
        0.04, 0.915,
        f"Same coding agent, same {task_count} Tasks, two versions\nof one app with identical behavior",
        fontsize=16, color=TEXT_SECONDARY, va="top",
    )
    for axis, (title, hint, value_of, count_of, detail_of, format_value, fixed_top) in zip(axes, panels):
        values = [value_of(summary[variant]) for variant in variants]
        counts = [count_of(summary[variant]) for variant in variants]
        _draw_panel(axis, variants, values, counts, colors, format_value, fixed_top)
        if detail_of:
            for position, variant in enumerate(variants):
                axis.text(position, -0.14, detail_of(summary[variant]), transform=axis.get_xaxis_transform(),
                          ha="center", va="top", fontsize=12, color=TEXT_SECONDARY)
        axis.set_title(f"{title}\n", fontsize=17, weight="bold", loc="left")
        axis.text(0, 1.02, hint, transform=axis.transAxes, fontsize=13, color=TEXT_SECONDARY)
    figure.text(
        0.04, 0.05,
        "n = Runs counted. Capped = Runs stopped at the 40-turn or 15-minute cap.\n"
        "A Run succeeds when the Hidden Tests and the visible tests pass and the agent\n"
        "stays within its caps. Cost and turns average only the Runs that recorded them,\n"
        "so a Run killed at the time cap drops out.",
        fontsize=11, color=TEXT_SECONDARY,
    )
    return figure


def _draw_panel(axis, variants, values, counts, colors, format_value, fixed_top) -> None:
    """Bars from zero, one per variant, with the value on top and n under the name."""
    positions = range(len(variants))
    recorded = [value for value in values if value is not None]
    top = fixed_top or max(recorded, default=0) or 1
    axis.set_ylim(0, top * 1.15)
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
    """The chart says every variant got the same Tasks. Warn when the CSV disagrees."""
    task_sets = {
        variant: {run["task"] for run in runs if run["variant"] == variant}
        for variant in _variants(runs)
    }
    if len({frozenset(tasks) for tasks in task_sets.values()}) > 1:
        print("Warning: the variants do not have the same Tasks, so the chart compares"
              " different work. See the per-Task table.", file=sys.stderr)


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--results", type=Path, default=DEFAULT_RESULTS_PATH)
    parser.add_argument("--chart", type=Path, default=DEFAULT_CHART_PATH)
    parser.add_argument("--table", type=Path, default=DEFAULT_TABLE_PATH)
    args = parser.parse_args(argv)
    runs = load_runs(args.results)
    if not runs:
        sys.exit(f"No Runs in {args.results}")
    _warn_if_task_sets_differ(runs)
    write_chart(runs, args.chart)
    table = per_task_table(runs)
    args.table.parent.mkdir(parents=True, exist_ok=True)
    args.table.write_text(table)
    print(table, end="")
    print(f"Chart written to {args.chart}")
    print(f"Table written to {args.table}")


if __name__ == "__main__":
    main()
