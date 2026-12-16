"""Draw copied-rule tasks against the other tasks, cost and turns.

Usage: python3 reports/large/copied_rules_vs_other_tasks_chart.py results/large/results.csv reports/large/copied-rules-vs-other-tasks.png
"""
import csv
import statistics
import sys
from decimal import ROUND_HALF_UP, Decimal

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

src, out = sys.argv[1], sys.argv[2]
with open(src, newline="") as file:
    rows = list(csv.DictReader(file))

CLEAN, MESSY = "#257de0", "#f47230"
INK, INK2 = "#191919", "#666666"
GROUPS = [("Rule copied\nin 4 places", ("06", "07", "08")), ("Other\nchanges", ("09", "10"))]
PANELS = [("cost_usd", "Cost per run", lambda v: f"${v:.2f}"), ("turns", "Turns per run", lambda v: str(Decimal(f"{v:.6f}").quantize(Decimal("0.1"), ROUND_HALF_UP)))]


def mean(variant, key, tasks):
    return statistics.mean(float(r[key]) for r in rows if r["variant"] == variant and r["task"][:2] in tasks)


plt.rcParams["font.family"] = "DejaVu Sans"
fig, axes = plt.subplots(1, 2, figsize=(8, 8))
fig.subplots_adjust(left=0.06, right=0.96, top=0.66, bottom=0.21, wspace=0.14)
for ax, (key, title, fmt) in zip(axes, PANELS):
    top = max(mean(v, key, tasks) for v in ("clean", "messy") for _, tasks in GROUPS)
    for x, (_, tasks) in enumerate(GROUPS):
        clean, messy = mean("clean", key, tasks), mean("messy", key, tasks)
        for dx, value, color in ((-0.19, clean, CLEAN), (0.19, messy, MESSY)):
            ax.bar(x + dx, value, width=0.35, color=color)
            ax.text(x + dx, value + top * 0.02, fmt(value), ha="center", fontsize=15, color=INK)
        ax.text(x, max(clean, messy) + top * 0.12, f"{100 * (messy / clean - 1):+.0f}%",
                ha="center", fontsize=23, fontweight="bold", color=INK)
    ax.set_title(title, loc="left", fontsize=17, fontweight="bold", color=INK, pad=10)
    ax.set_xticks(range(len(GROUPS)), [label for label, _ in GROUPS], fontsize=14, color=INK)
    ax.set_yticks([])
    ax.set_ylim(0, top * 1.28)
    ax.tick_params(length=0)
    for side in ("top", "right", "left"):
        ax.spines[side].set_visible(False)
    ax.spines["bottom"].set_color("#cccccc")

fig.text(0.06, 0.875, "Copied rules made the\nAI agent work harder", fontsize=26, fontweight="bold", color=INK)
fig.text(0.06, 0.83, "Same app, clean and messy variant. All 100 runs passed.", fontsize=14, color=INK2)
fig.legend(handles=[plt.Rectangle((0, 0), 1, 1, color=CLEAN, label="Clean code"),
                    plt.Rectangle((0, 0), 1, 1, color=MESSY, label="Messy code")],
           loc="upper left", bbox_to_anchor=(0.045, 0.805), ncol=2, frameon=False, fontsize=14)
fig.text(0.06, 0.04, "Averages. 13,500-line app, Sonnet 5.5 in Claude Code, 10 runs per change and variant.\n"
         "3 changes touch a copied rule, 2 do not. Turns = tool calls + 1. Cost = API price estimate.", fontsize=11, color=INK2, linespacing=1.5)
fig.savefig(out, dpi=150, facecolor="white")
