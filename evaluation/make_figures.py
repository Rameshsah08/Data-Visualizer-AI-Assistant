"""Draw the evaluation figures used in the portfolio from the saved results. Run: python -m evaluation.make_figures"""
import json
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

R = Path(__file__).parent / "results"
INK, MUTED, GRID, A, B = "#0F172A", "#64748B", "#E5E7EF", "#4F46E5", "#D97706"
plt.rcParams.update({"font.family": "DejaVu Sans", "axes.edgecolor": GRID, "axes.labelcolor": MUTED,
                     "xtick.color": MUTED, "ytick.color": MUTED, "axes.spines.top": False, "axes.spines.right": False})

v = json.load(open(R / "verifier.json"))
fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(10, 3.9), dpi=200, gridspec_kw={"width_ratios": [1.15, 1]})

kinds = [("correct", "Correct\nnumber"), ("rounding_ok", "Rounded\n0.4%"),
         ("wrong_number", "Wrong\nnumber"), ("missing_tag", "No evidence\ntag"),
         ("wrong_tag", "Another\nfact's tag")]
vals = [100 * v["by_kind"][k]["flagged"] / v["by_kind"][k]["cases"] for k, _ in kinds]
cols = [MUTED, MUTED, A, A, A]
bars = ax1.bar(range(5), vals, color=cols, width=0.62)
for i, (b, val) in enumerate(zip(bars, vals)):
    ax1.text(i, val + 2, f"{val:.0f}%", ha="center", color=INK, fontsize=9, fontweight="bold")
ax1.set_xticks(range(5), [l for _, l in kinds], fontsize=8.5)
ax1.text(0.5, 108, "grey: should pass", ha="center", color=MUTED, fontsize=8)
ax1.text(3, 108, "indigo: should be caught", ha="center", color=A, fontsize=8)
ax1.set_ylim(0, 118); ax1.set_ylabel("Answers flagged by the checker (%)")
ax1.set_title("What the checker flags (21 cases each)", loc="left", color=INK, fontsize=10, fontweight="bold")
ax1.yaxis.grid(True, color=GRID); ax1.set_axisbelow(True)

sw = v["tolerance_sweep"]
tol = [float(t) * 100 for t in sw]
missed = [sw[t]["wrong_tag_missed"] for t in sw]
fa = [sw[t]["rounding_falsely_flagged"] for t in sw]
ax2.plot(tol, missed, marker="o", color=A, lw=2)
ax2.plot(tol, fa, marker="o", color=B, lw=2)
ax2.set_xscale("log"); ax2.set_xticks(tol, [f"{t:g}%" for t in tol])
ax2.set_xlabel("Rounding tolerance of the checker"); ax2.set_ylabel("Cases out of 21")
ax2.text(0.12, 19.5, "Rounded answers wrongly flagged", color=B, fontsize=8.5)
ax2.text(1.2, 3.2, "Wrong-tag answers missed", color=A, fontsize=8.5)
ax2.set_ylim(-1.5, 23)
ax2.set_title("Strict vs lenient tolerance", loc="left", color=INK, fontsize=10, fontweight="bold")
ax2.yaxis.grid(True, color=GRID); ax2.set_axisbelow(True)
fig.tight_layout()
fig.savefig(R / "figure_verifier.png")
print("saved")
