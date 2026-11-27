"""Figure for E7 (API system) from results/api.json. Run: python -m evaluation.make_api_figure"""
import json
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

R = Path(__file__).resolve().parent / "results"
d = json.loads((R / "api.json").read_text())
fig, ax = plt.subplots(1, 2, figsize=(10, 3.6), gridspec_kw={"width_ratios": [1.1, 1]})
groups = list(d["by_group"])
ok = [d["by_group"][g][0] for g in groups]
tot = [d["by_group"][g][1] for g in groups]
ax[0].barh(groups, tot, color="#E5E7EB", label="scenarios")
ax[0].barh(groups, ok, color="#4F46E5", label="passed")
for i, (o, t) in enumerate(zip(ok, tot)):
    ax[0].text(t + 0.2, i, f"{o} of {t}", va="center", fontsize=9)
ax[0].set_xlim(0, max(tot) + 3); ax[0].invert_yaxis()
ax[0].set_title("Compatibility scenarios passed", fontsize=10); ax[0].legend(frameon=False, fontsize=8, loc="lower right")
labels = ["Probes refused or handled", "Probes whose message leaked a secret"]
vals = [d["probes_handled"], d["probes_leaking_secret"]]
ax[1].barh(labels, vals, color=["#047857", "#B91C1C"]); ax[1].set_xlim(0, d["probes"] + 3); ax[1].invert_yaxis()
for i, v in enumerate(vals):
    ax[1].text(v + 0.2, i, f"{v} of {d['probes']}", va="center", fontsize=9)
ax[1].set_title("Security probes", fontsize=10)
for a in ax:
    for s in ("top", "right"):
        a.spines[s].set_visible(False)
plt.tight_layout(); plt.savefig(R / "figure_api.png", dpi=170); print("saved")
