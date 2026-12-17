"""Draw average tokens and tool calls per run for each task, clean against messy.

Usage: python3 -m reports.tokens_and_tool_calls_by_task_chart large
       python3 -m reports.tokens_and_tool_calls_by_task_chart small

Reads results/<app>/results.csv and writes reports/<app>/tokens-and-tool-calls-by-task.png.
Needs matplotlib, listed in reports/requirements.txt.
"""
import csv
import statistics
import sys
import textwrap
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

CLEAN, MESSY = "#c6a065", "#42bbcc"
INK, INK2 = "#191919", "#666666"
REPO_ROOT = Path(__file__).resolve().parent.parent
# Each app has its size and its tasks, as (task, label) pairs.
APPS = {
    "large": ("13.5k lines", [
        ("06-tax-rounding", "Round half cents of tax to the nearest even cent"),
        ("07-change-day-counts-as-used", "Charge customers for the day they change, pause or cancel a subscription"),
        ("08-small-leftovers-count-as-paid", "Ignore unpaid amounts under 1.00"),
        ("09-loyal-subscriber-renewal", "Give subscribers 5% off the price from their third renewal on"),
        ("10-higher-reminder-fees", "Raise the fees for late payment reminders"),
    ]),
    "small": ("900 lines", [
        ("01-bulk-discount", "Take 10% off a line with 10 or more units"),
        ("02-platinum-tier", "Add a Platinum customer tier above Gold"),
        ("03-product-code-matching", "Ignore case, spaces and dashes in product codes"),
        ("04-zero-rated-discount-tax", "Spread discounts over zero-rated items too"),
        ("05-late-fee-after-due-date", "Charge late fees only after the due date"),
    ]),
}
# Metric name, center of its pair of bars, hatch, value of one run, label format.
METRICS = [
    ("Tokens", -0.197, None, lambda run: int(run["input_tokens"]) + int(run["output_tokens"]),
     lambda value: f"{value / 1000:.0f}k"),
    # The turns column counts the tool calls plus 1 for the final answer.
    ("Tool calls", 0.197, "//", lambda run: int(run["turns"]) - 1, lambda value: f"{value:.0f}"),
]
WIDTH = 0.175

if len(sys.argv) != 2 or sys.argv[1] not in APPS:
    sys.exit(__doc__)
app = sys.argv[1]
SIZE, TASKS = APPS[app]
with open(REPO_ROOT / "results" / app / "results.csv", newline="") as file:
    runs = list(csv.DictReader(file))

fig, ax = plt.subplots(figsize=(13.4, 7.42))
fig.subplots_adjust(left=0.063, right=0.99, top=0.983, bottom=0.373)
for name, center, hatch, value_of, label_of in METRICS:
    means = {(task, variant): statistics.mean(
                 value_of(run) for run in runs if run["task"] == task and run["variant"] == variant)
             for task, _ in TASKS for variant in ("clean", "messy")}
    # Tokens and tool calls have different units, so each metric is scaled to its own tallest bar.
    tallest = max(means.values())
    for i, (task, _) in enumerate(TASKS):
        for variant, color, side in (("clean", CLEAN, -1), ("messy", MESSY, 1)):
            mean = means[task, variant]
            x = i + center + side * (WIDTH / 2 + 0.006)
            ax.bar(x, mean / tallest, WIDTH, color=color, hatch=hatch, edgecolor="white", linewidth=0, label=f"{variant.capitalize()} codebase")
            ax.text(x, mean / tallest + 0.012, label_of(mean), ha="center", va="bottom", fontsize=10, color=INK)
            print(task, variant, name, round(mean, 1))
        ax.text(i + center, -0.02, name, ha="center", va="top", fontsize=11, color=INK2)
for i, (_, label) in enumerate(TASKS):
    text = textwrap.fill(f"Task {i + 1}: {label[0].lower()}{label[1:]}", 23)
    ax.text(i, -0.085, text.replace(f"Task {i + 1}:", rf"$\bf{{Task\ {i + 1}}}$:"), ha="center", va="top", fontsize=12,
            linespacing=1.35, color=INK)
ax.text(-0.56, 0.5, "Average per run (lower is better)", ha="right", va="center", rotation=90, fontsize=12,
        fontweight="bold", color=INK)
ax.axhline(0, color="#cccccc", lw=1)
ax.set_xlim(-0.5, len(TASKS) - 0.5)
ax.set_ylim(0, 1.08)
ax.axis("off")
handles, labels = ax.get_legend_handles_labels()
fig.legend(handles[:2], labels[:2], loc="upper right", bbox_to_anchor=(0.99, 0.985), ncol=1, frameon=False, fontsize=13)
# The title block on the left is centered on the height of the notes on the right.
fig.text(0.332, 0.101, "Impact of codebase quality on AI coding agent efficiency",
         ha="center", va="bottom", fontsize=18, fontweight="bold", color=INK)
fig.text(0.332, 0.083, "Comparison of token consumption and tool calls in clean vs messy codebases",
         ha="center", va="top", fontsize=13, color=INK2)
fig.text(0.71, 0.031, "\n".join([
    "- Agent: Sonnet 5.5 in Claude Code.",
    f"- Codebase: a basic invoicing app of {SIZE}.",
    "- Runs: 10 runs per task and codebase variant.",
    "- Tokens and tool calls use separate scales.",
]), va="bottom", fontsize=10.5, linespacing=1.7, color=INK2)
fig.savefig(REPO_ROOT / "reports" / app / "tokens-and-tool-calls-by-task.png", dpi=150, facecolor="white")
