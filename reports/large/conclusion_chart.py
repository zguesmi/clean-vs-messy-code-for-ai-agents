import csv, statistics as st, sys
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

src, out = sys.argv[1], sys.argv[2]
rows = list(csv.DictReader(open(src)))
CLEAN, MESSY = "#257de0", "#f47230"
INK, INK2, GRID = "#191919", "#666666", "#e6e6e6"
TASKS = [
    ("06-tax-rounding", "06 Tax rounding", "rule in 4 copies"),
    ("07-change-day-counts-as-used", "07 Change day counts as used", "rule in 4 copies"),
    ("08-small-leftovers-count-as-paid", "08 Small leftovers count as paid", "rule in 4 copies"),
    ("09-loyal-subscriber-renewal", "09 Loyal subscriber renewal", "unused function nearby"),
    ("10-higher-reminder-fees", "10 Higher reminder fees", "misleading function name"),
    (None, "All tasks", "50 runs per variant"),
]

def vals(task, variant, key):
    return [float(r[key]) for r in rows
            if r["variant"] == variant and (task is None or r["task"] == task) and r[key]]

plt.rcParams.update({"font.family": "DejaVu Sans", "font.size": 11})
fig, axes = plt.subplots(1, 2, figsize=(13, 6.6), sharey=True)
fig.subplots_adjust(left=0.25, right=0.97, top=0.72, bottom=0.14, wspace=0.12)

panels = [("cost_usd", "Cost per run", "USD", lambda v: f"${v:.2f}"),
          ("turns", "Turns per run", "tool calls + 1", lambda v: f"{v:.0f}")]
n = len(TASKS)
for ax, (key, title, unit, fmt) in zip(axes, panels):
    for i, (task, label, kind) in enumerate(TASKS):
        y = n - 1 - i + (0 if task else -0.25)
        c, m = vals(task, "clean", key), vals(task, "messy", key)
        cm, mm = st.mean(c), st.mean(m)
        right = 0
        for vs, mean, col, dy in ((c, cm, CLEAN, 0.13), (m, mm, MESSY, -0.13)):
            sd = st.stdev(vs)
            right = max(right, mean + sd)
            ax.plot([mean - sd, mean + sd], [y + dy, y + dy], color=col, alpha=0.3, lw=5, solid_capstyle="round", zorder=1)
            ax.scatter([mean], [y + dy], s=95, color=col, edgecolor="white", linewidth=2, zorder=3)
        pct = 100 * (mm - cm) / cm
        ax.annotate(f"{pct:+.0f}%", xy=(right, y), xytext=(14, 0), textcoords="offset points",
                    va="center", fontsize=11, fontweight="bold" if task is None else "normal", color=INK)
    ax.set_title(title, loc="left", fontsize=14, fontweight="bold", color=INK, pad=22)
    ax.text(0, 1.015, f"mean, shaded band = ±1 standard deviation ({unit})", transform=ax.transAxes,
            fontsize=10, color=INK2)
    ax.grid(axis="x", color=GRID, lw=1)
    ax.set_axisbelow(True)
    for s in ("top", "right", "left"):
        ax.spines[s].set_visible(False)
    ax.spines["bottom"].set_color("#cccccc")
    ax.tick_params(axis="y", length=0)
    ax.tick_params(axis="x", colors=INK2)
    ax.xaxis.set_major_formatter(matplotlib.ticker.FuncFormatter(lambda v, _, fmt=fmt: fmt(v)))
    lo, hi = ax.get_xlim()
    ax.set_xlim(0, hi * 1.12)
    ax.axhline(0.5, color="#cccccc", lw=1)

ys = [n - 1 - i + (0 if t else -0.25) for i, (t, _, _) in enumerate(TASKS)]
axes[0].set_yticks(ys)
axes[0].set_yticklabels([""] * n)
for y, (task, label, kind) in zip(ys, TASKS):
    axes[0].text(-0.03, y + 0.12, label, transform=axes[0].get_yaxis_transform(), ha="right", va="center",
                 fontsize=11.5, color=INK, fontweight="bold" if task is None else "normal")
    axes[0].text(-0.03, y - 0.2, kind, transform=axes[0].get_yaxis_transform(), ha="right", va="center",
                 fontsize=9.5, color=INK2)

fig.text(0.025, 0.93, "Messy code made the agent work harder. It never made it fail.",
         fontsize=19, fontweight="bold", color=INK)
fig.text(0.025, 0.885, "Sonnet 5.5 in Claude Code, 5 tasks on a 13,500-line app, 10 runs per task and variant. "
         "All 100 runs passed.", fontsize=12, color=INK2)
from matplotlib.lines import Line2D
fig.legend(handles=[Line2D([], [], marker="o", ls="", ms=10, color=CLEAN, label="Clean variant"),
                    Line2D([], [], marker="o", ls="", ms=10, color=MESSY, label="Messy variant")],
           loc="upper left", bbox_to_anchor=(0.018, 0.865), ncol=2, frameon=False, fontsize=11.5)
fig.text(0.025, 0.035, "Labels show messy minus clean as a share of clean. Cost is an API price estimate. Both variants pass the same visible tests. "
         "Data: results/large/results.csv.", fontsize=9.5, color=INK2)
fig.savefig(out, dpi=150, facecolor="white")
