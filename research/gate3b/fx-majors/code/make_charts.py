"""Charts for Gate 3B FX majors (reads saved results only; no backtests)."""

import json
from pathlib import Path
import numpy as np
import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt

OUT = Path(__file__).resolve().parents[0]
PAIRS = ["EURUSD", "GBPUSD", "USDJPY", "USDCHF", "AUDUSD", "NZDUSD", "USDCAD"]
PROFS = [("exness-standard-cent", "Cent"), ("exness-standard", "Standard")]
HORS = ["swing", "intraday"]
res = {s: json.loads((OUT / "results" / f"{s}.json").read_text()) for s in PAIRS}

# Chart 1: cell-level OOS (dev walk-forward span) Sharpe and holdout Sharpe of the cell's reported candidate
rows, labels = [], []
for s in PAIRS:
    for h in HORS:
        for pid, pn in PROFS:
            c = res[s]["horizons"][h][pid]
            best = [
                n
                for n in c["nominated"]
                if n["spec_id"] == c["best_candidate"]
                and n["timeframe"] == c["best_timeframe"]
            ][0]
            rows.append(
                (
                    best["oos_1x"]["sharpe"],
                    best["holdout_oneshot"]["sharpe"],
                    c["cell_verdict"],
                )
            )
            labels.append(
                f"{s} {h[:5]} {pn} [{c['cell_verdict']}]: {best['timeframe']} {best['spec_id']}"
            )
oos = np.array([r[0] for r in rows])
ho = np.array([r[1] for r in rows])
fig, ax = plt.subplots(figsize=(10, 10))
im = ax.imshow(np.c_[oos, ho], cmap="RdYlGn", vmin=-1.5, vmax=1.5, aspect="auto")
ax.set_xticks([0, 1])
ax.set_xticklabels(["Dev-OOS Sharpe (1.0x)", "Holdout 2025-26 Sharpe (1.0x)"])
ax.set_yticks(range(len(labels)))
ax.set_yticklabels(labels, fontsize=8)
for i, r in enumerate(rows):
    ax.text(0, i, f"{r[0]:+.2f}", ha="center", va="center", fontsize=8)
    ax.text(1, i, f"{r[1]:+.2f}", ha="center", va="center", fontsize=8)
ax.set_title("FX majors: reported candidate per pair x horizon x profile")
fig.colorbar(im, ax=ax, fraction=0.04)
fig.tight_layout()
fig.savefig(OUT / "charts" / "cell_oos_vs_holdout.png", dpi=130)
plt.close(fig)

# Chart 2: all 39 nominated configs, dev-OOS vs holdout Sharpe
fig, ax = plt.subplots(figsize=(8, 6.5))
for s in PAIRS:
    for h in HORS:
        for pid, pn in PROFS:
            for n in res[s]["horizons"][h][pid]["nominated"]:
                x = n["oos_1x"]["sharpe"]
                y = n["holdout_oneshot"]["sharpe"]
                col = (
                    "tab:green"
                    if n["verdict"] == "WATCHLIST"
                    else (
                        "tab:blue" if n["verdict"] == "ADMIT-CANDIDATE" else "tab:gray"
                    )
                )
                ax.scatter(
                    x,
                    y,
                    c=col,
                    marker="o" if pn == "Cent" else "s",
                    s=45,
                    edgecolor="k",
                    linewidth=0.4,
                )
                if n["verdict"] != "NO TRADE" or (s == "USDCAD" and y > 1.0):
                    ax.annotate(
                        f"{s} {n['timeframe']} {n['spec_id']} {pn}",
                        (x, y),
                        fontsize=6.5,
                        xytext=(4, 3),
                        textcoords="offset points",
                    )
ax.axhline(0, color="k", lw=0.6)
ax.axvline(0, color="k", lw=0.6)
ax.axvline(0.4, color="tab:blue", lw=0.6, ls="--", label="admit OOS Sharpe 0.40")
ax.set_xlabel("Development OOS Sharpe (1.0x costs)")
ax.set_ylabel("One-shot holdout Sharpe 2025-01 -> end")
ax.set_title(
    "All 39 nominated configs: dev-OOS vs holdout (green = WATCHLIST, grey = NO TRADE)\ncircles = Cent, squares = Standard"
)
ax.legend(fontsize=8)
fig.tight_layout()
fig.savefig(OUT / "charts" / "nominated_oos_vs_holdout_scatter.png", dpi=130)
plt.close(fig)

# Chart 3: cost sensitivity (dev OOS) of the reported candidate per cell
fig, ax = plt.subplots(figsize=(11, 6))
x = np.arange(len(labels))
w = 0.27
bests = []
for s in PAIRS:
    for h in HORS:
        for pid, pn in PROFS:
            c = res[s]["horizons"][h][pid]
            bests.append(
                [
                    n
                    for n in c["nominated"]
                    if n["spec_id"] == c["best_candidate"]
                    and n["timeframe"] == c["best_timeframe"]
                ][0]
            )
for k, m in enumerate(("1.0x", "1.5x", "2.0x")):
    ax.bar(
        x + (k - 1) * w,
        [b["cost_stress"][m]["sharpe"] for b in bests],
        w,
        label=f"{m} costs",
    )
ax.axhline(0, color="k", lw=0.6)
ax.set_xticks(x)
ax.set_xticklabels(
    [l.split(":")[0] for l in labels], rotation=75, fontsize=7, ha="right"
)
ax.set_ylabel("Dev-OOS Sharpe")
ax.set_title("Cost sensitivity of the reported candidate per cell (development OOS)")
ax.legend()
fig.tight_layout()
fig.savefig(OUT / "charts" / "cost_sensitivity.png", dpi=130)
plt.close(fig)
print("charts written")
