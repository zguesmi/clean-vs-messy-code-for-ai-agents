"""Draw average tokens and turns per run for each feature, clean against messy.

Usage: python3 reports/large/tokens_and_turns_by_task_chart.py results/large/results.csv out.png
"""
import csv
import statistics
import sys
import textwrap

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

CLEAN, MESSY = "#6648df", "#f6aa33"
INK, INK2 = "#191919", "#666666"
FEATURES = [
    ("06-tax-rounding", "Round half cents of tax to the nearest even cent"),
    ("07-change-day-counts-as-used", "Charge customers for the day they change, pause or cancel a subscription"),
    ("08-small-leftovers-count-as-paid", "Ignore unpaid amounts under 1.00"),
    ("09-loyal-subscriber-renewal", "Give subscribers 5% off the price from their third renewal on"),
    ("10-higher-reminder-fees", "Raise the fees for late payment reminders"),
]
# Metric name, center of its pair of bars, hatch, value of one run, label format.
METRICS = [
    ("Tokens", -0.197, None, lambda run: int(run["input_tokens"]) + int(run["output_tokens"]),
     lambda value: f"{value / 1000:.0f}k"),
    ("Turns", 0.197, "//", lambda run: int(run["turns"]), lambda value: f"{value:.0f}"),
]
WIDTH = 0.175

with open(sys.argv[1], newline="") as file:
    runs = list(csv.DictReader(file))

fig, ax = plt.subplots(figsize=(13.4, 8.7))
fig.subplots_adjust(left=0.063, right=0.99, top=0.836, bottom=0.345)
for name, center, hatch, value_of, label_of in METRICS:
    means = {(task, variant): statistics.mean(
                 value_of(run) for run in runs if run["task"] == task and run["variant"] == variant)
             for task, _ in FEATURES for variant in ("clean", "messy")}
    # Tokens and turns have different units, so each metric is scaled to its own tallest bar.
    tallest = max(means.values())
    for i, (task, _) in enumerate(FEATURES):
        for variant, color, side in (("clean", CLEAN, -1), ("messy", MESSY, 1)):
            mean = means[task, variant]
            x = i + center + side * (WIDTH / 2 + 0.006)
            ax.bar(x, mean / tallest, WIDTH, color=color, hatch=hatch, edgecolor="white", linewidth=0, label=f"{variant.capitalize()} codebase")
            ax.text(x, mean / tallest + 0.012, label_of(mean), ha="center", va="bottom", fontsize=10, color=INK)
            print(task, variant, name, round(mean, 1))
        ax.text(i + center, -0.02, name, ha="center", va="top", fontsize=11, color=INK2)
for i, (_, label) in enumerate(FEATURES):
    text = textwrap.fill(f"Feature: {label[0].lower()}{label[1:]}", 23)
    ax.text(i, -0.085, text.replace("Feature:", r"$\bf{Feature}$:"), ha="center", va="top", fontsize=12,
            linespacing=1.35, color=INK)
ax.text(-0.56, 0.5, "Average per run (lower is better)", ha="right", va="center", rotation=90, fontsize=12,
        fontweight="bold", color=INK)
ax.axhline(0, color="#cccccc", lw=1)
ax.set_xlim(-0.5, len(FEATURES) - 0.5)
ax.set_ylim(0, 1.08)
ax.axis("off")
handles, labels = ax.get_legend_handles_labels()
fig.legend(handles[:2], labels[:2], loc="upper left", bbox_to_anchor=(0.022, 0.903), ncol=2, frameon=False, fontsize=13)
fig.text(0.03, 0.953, "How codebase quality affects AI coding agent efficiency",
         fontsize=18, fontweight="bold", color=INK)
fig.text(0.03, 0.917, "Comparison of AI coding agent effort in clean vs messy codebases", fontsize=13, color=INK2)
fig.text(0.03, 0.025, "\n".join([
    "- Agent: Sonnet 5.5 in Claude Code.",
    "- Codebase: a billing app of 13k lines.",
    "- Runs: 10 runs of the same task per feature and codebase, 100 in total.",
    "- Tokens = input (with cache) + output.",
    "- Turns = tool calls + 1.",
    "- Tokens and turns use separate scales.",
]), fontsize=10.5, linespacing=1.5, color=INK2)
fig.savefig(sys.argv[2], dpi=150, facecolor="white")
