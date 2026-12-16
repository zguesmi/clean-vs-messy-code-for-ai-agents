"""Draw two charts of cost and turns: the change on messy code, and every run.

Usage: python3 -m reports.charts_by_task large
       python3 -m reports.charts_by_task small

Reads results/<app>/results.csv. Writes change-by-task.png and every-run-by-task.png
to reports/<app>/. Needs matplotlib, listed in reports/requirements.txt.
"""
import csv
import statistics
import sys
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.lines import Line2D
from matplotlib.patches import Patch
from matplotlib.transforms import blended_transform_factory

REPO_ROOT = Path(__file__).resolve().parent.parent
CLEAN, MESSY, LUCK = "#257de0", "#f47230", "#b8b8b8"
INK, INK2, LINE = "#191919", "#666666", "#cccccc"
ROW_HEIGHT = 1.2
METRICS = [("cost_usd", "Cost per run"), ("turns", "Turns per run")]
# Each app has its size and its groups of tasks: group title, then (task, label) pairs.
APPS = {
    "large": ("13,500-line app", [
        ("Rule copied in 4 places", [
            ("06-tax-rounding", "Tax rounding"),
            ("07-change-day-counts-as-used", "Change day counts\nas used"),
            ("08-small-leftovers-count-as-paid", "Small leftovers\ncount as paid"),
        ]),
        ("Other changes", [
            ("09-loyal-subscriber-renewal", "Loyal subscriber\nrenewal"),
            ("10-higher-reminder-fees", "Higher reminder\nfees"),
        ]),
    ]),
    "small": ("900-line app", [
        ("All changes", [
            ("01-bulk-discount", "Bulk discount"),
            ("02-platinum-tier", "Platinum tier"),
            ("03-product-code-matching", "Product code\nmatching"),
            ("04-zero-rated-discount-tax", "Zero-rated\ndiscount tax"),
            ("05-late-fee-after-due-date", "Late fee after\ndue date"),
        ]),
    ]),
}

def values(runs, task, variant, metric):
    return [float(run[metric]) for run in runs if run["task"] == task and run["variant"] == variant]


def change(clean, messy):
    """Messy minus clean as a share of clean."""
    return statistics.mean(messy) / statistics.mean(clean) - 1


def can_be_luck(clean, messy):
    """True unless the gap is larger than the standard deviation of both variants."""
    gap = abs(statistics.mean(messy) - statistics.mean(clean))
    return gap <= max(statistics.stdev(clean), statistics.stdev(messy))


def place_rows(groups):
    """Return the y position of each group title and of each task, from the top down.

    A single group needs no title, because it holds all the tasks.
    """
    titles, tasks, y = [], [], 0.0
    for title, members in groups:
        if len(groups) > 1:
            titles.append((y, title))
            y -= 0.75
        for task, label in members:
            tasks.append((y, task, label))
            y -= ROW_HEIGHT

    return titles, tasks


def draw_frame(groups, title, subtitle, height):
    """Make the figure with its title, one panel per metric, and the task labels on the left."""
    fig, axes = plt.subplots(1, 2, figsize=(10, height))
    fig.subplots_adjust(left=0.28, right=0.97, top=1 - 2.35 / height, bottom=1.25 / height, wspace=0.1)
    fig.text(0.03, 1 - 0.6 / height, title, fontsize=24, fontweight="bold", color=INK)
    fig.text(0.03, 1 - 1.0 / height, subtitle, fontsize=14, color=INK2)
    titles, tasks = place_rows(groups)
    for ax, (_, metric_title) in zip(axes, METRICS):
        ax.set_title(metric_title, loc="left", fontsize=17, fontweight="bold", color=INK, pad=8)
        ax.set_ylim(tasks[-1][0] - ROW_HEIGHT / 2, 0.35 if titles else ROW_HEIGHT / 2)
        ax.set_yticks([])
        ax.tick_params(length=0, labelsize=12, labelcolor=INK2)
        ax.set_axisbelow(True)
        for side in ax.spines.values():
            side.set_visible(False)
    # x in figure coordinates, y in data coordinates.
    beside = blended_transform_factory(fig.transFigure, axes[0].transData)
    for y, text in titles:
        axes[0].text(0.03, y, text, transform=beside, va="center", fontsize=13,
                     fontweight="bold", color=INK)
    for y, _, label in tasks:
        axes[0].text(0.03, y, label, transform=beside, va="center", fontsize=13, color=INK)
    return fig, axes, tasks


def draw_change(runs, app, out):
    size, groups = APPS[app]
    height = 8.6 if app == "large" else 7.6
    fig, axes, tasks = draw_frame(
        groups, "How much more work is messy code?",
        f"Change on the messy variant, compared with the clean one. {size}.", height)
    changes = {}
    for metric, _ in METRICS:
        for _, task, _ in tasks:
            pair = values(runs, task, "clean", metric), values(runs, task, "messy", metric)
            changes[metric, task] = change(*pair), can_be_luck(*pair)
    # Both panels share one scale, so bar lengths compare across them.
    low = min(0, min(value for value, _ in changes.values()))
    high = max(value for value, _ in changes.values())
    room = 0.28 * (high - low)
    for ax, (metric, _) in zip(axes, METRICS):
        for y, task, _ in tasks:
            value, luck = changes[metric, task]
            ax.barh(y, value, height=0.6, color=LUCK if luck else MESSY)
            ax.annotate(f"{100 * value:+.0f}%", (value, y), xytext=(6 if value >= 0 else -6, 0),
                        textcoords="offset points", va="center", ha="left" if value >= 0 else "right",
                        fontsize=16, fontweight="normal" if luck else "bold", color=INK2 if luck else INK)
        ax.axvline(0, color=INK2, lw=1)
        ax.set_xlim(low - (room if low < 0 else 0), high + 1.5 * room)
        ax.set_xticks([])
    fig.legend(handles=[Patch(color=MESSY, label="Larger than the spread between runs"),
                        Patch(color=LUCK, label="Can be luck")],
               loc="upper left", bbox_to_anchor=(0.018, 1 - 1.2 / height), ncol=2, frameon=False, fontsize=13)
    fig.text(0.03, 0.3 / height,
             "Right of the line: messy took more. Left: messy took less. Average of 10 runs per task and variant.\n"
             "Can be luck = the gap is not larger than the standard deviation of both variants. All 100 runs passed.\n"
             "Sonnet 5.5 in Claude Code. Cost is an API price estimate. Turns = tool calls + 1.",
             fontsize=11, color=INK2, linespacing=1.4)
    fig.savefig(out, dpi=150, facecolor="white")
    plt.close(fig)


def spread_dots(points, width, height, limit):
    """Pair each point with the smallest vertical offset that keeps the dots apart.

    width and height are the size of one dot in data units. limit is the largest offset.
    """
    steps = int(limit / (height / 4))
    offsets = sorted((level * height / 4 for level in range(-steps, steps + 1)), key=abs)
    placed = []
    for point in sorted(points):
        for offset in offsets:
            if all(((point - x) / width) ** 2 + ((offset - dy) / height) ** 2 > 0.99 for x, dy in placed):
                break
        else:
            raise ValueError(f"No free place for the dot at {point}")
        placed.append((point, offset))
    return placed


def draw_every_run(runs, app, out):
    size, groups = APPS[app]
    height = 12 if app == "large" else 10.5
    fig, axes, tasks = draw_frame(
        groups, "Every run, clean against messy",
        f"One dot is one run. The vertical line is the average of 10 runs. {size}.", height)
    for ax, (metric, _) in zip(axes, METRICS):
        top = 1.06 * max(float(run[metric]) for run in runs)
        ax.set_xlim(0, top)
        for y, task, _ in tasks:
            for variant, color, dy in (("clean", CLEAN, 0.29), ("messy", MESSY, -0.29)):
                points = values(runs, task, variant, metric)
                placed = spread_dots(points, width=0.026 * top, height=0.08, limit=0.26)
                ax.scatter([x for x, _ in placed], [y + dy + offset for _, offset in placed],
                           s=34, color=color, edgecolor="white", linewidth=0.7, zorder=3)
                mean = statistics.mean(points)
                ax.plot([mean, mean], [y + dy - 0.26, y + dy + 0.26], color=INK, lw=2.2, zorder=2)
            ax.axhline(y - ROW_HEIGHT / 2, color="#eeeeee", lw=1)
        ax.grid(axis="x", color="#eeeeee", lw=1)
        ax.spines["bottom"].set_visible(True)
        ax.spines["bottom"].set_color(LINE)
        if metric == "cost_usd":
            ax.xaxis.set_major_formatter(lambda value, _: f"${value:.2f}")
            ax.xaxis.set_major_locator(matplotlib.ticker.MaxNLocator(4, steps=[1, 2, 5, 10]))
    dot = dict(marker="o", ls="", ms=8)
    fig.legend(handles=[Line2D([], [], color=CLEAN, label="Clean variant", **dot),
                        Line2D([], [], color=MESSY, label="Messy variant", **dot),
                        Line2D([], [], marker="|", ls="", ms=14, mew=2.2, color=INK, label="Average")],
               loc="upper left", bbox_to_anchor=(0.018, 1 - 1.2 / height), ncol=3, frameon=False, fontsize=13)
    fig.text(0.03, 0.25 / height,
             "Dots with close values are stacked. The height inside a row has no meaning. All 100 runs passed.\n"
             "Sonnet 5.5 in Claude Code. Cost is an API price estimate. Turns = tool calls + 1.",
             fontsize=11, color=INK2, linespacing=1.4)
    fig.savefig(out, dpi=150, facecolor="white")
    plt.close(fig)


def main():
    if len(sys.argv) != 2 or sys.argv[1] not in APPS:
        sys.exit(__doc__)
    app = sys.argv[1]
    with open(REPO_ROOT / "results" / app / "results.csv", newline="") as file:
        runs = list(csv.DictReader(file))
    plt.rcParams["font.family"] = "DejaVu Sans"
    out_dir = REPO_ROOT / "reports" / app
    draw_change(runs, app, out_dir / "change-by-task.png")
    draw_every_run(runs, app, out_dir / "every-run-by-task.png")


if __name__ == "__main__":
    main()
