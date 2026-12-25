"""Generate 3 publication-grade PNG charts for Gate 3B FX Crosses report."""

import json
from pathlib import Path
import numpy as np
import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt

OUT_DIR = Path(__file__).resolve().parent
CHARTS_DIR = OUT_DIR / "charts"
CHARTS_DIR.mkdir(parents=True, exist_ok=True)

summary = json.loads((OUT_DIR / "results" / "summary.json").read_text(encoding="utf-8"))
rows = summary["rows"]
crosses = [
    "EURGBP",
    "GBPJPY",
    "EURJPY",
    "AUDJPY",
    "AUDCAD",
    "GBPCHF",
    "CHFJPY",
    "NZDJPY",
]

# 1. Heatmap: Best OOS Sharpe across 8 Crosses x (Profile x Horizon)
cols = [
    ("exness-standard-cent", "swing", "Cent\nSwing"),
    ("exness-standard-cent", "intraday", "Cent\nIntraday"),
    ("exness-standard", "swing", "Std\nSwing"),
    ("exness-standard", "intraday", "Std\nIntraday"),
]
mat = np.zeros((len(crosses), len(cols)))
ann = [["" for _ in cols] for _ in crosses]
for i, sym in enumerate(crosses):
    for j, (pid, hor, _) in enumerate(cols):
        r = next(
            (
                x
                for x in rows
                if x["symbol"] == sym and x["profile"] == pid and x["horizon"] == hor
            ),
            None,
        )
        if r:
            mat[i, j] = r["oos_sharpe"]
            vtag = (
                "ADM"
                if r["verdict"] == "ADMIT-CANDIDATE"
                else ("WCH" if r["verdict"] == "WATCHLIST" else "NO")
            )
            ann[i][j] = f"{r['oos_sharpe']:+.2f}\n({r['best_timeframe']}, {vtag})"

fig, ax = plt.subplots(figsize=(9.5, 6.2), dpi=150)
im = ax.imshow(mat, cmap="RdYlGn", vmin=-0.8, vmax=0.8, aspect="auto")
ax.set_xticks(range(len(cols)))
ax.set_xticklabels([c[2] for c in cols], fontsize=10, fontweight="bold")
ax.set_yticks(range(len(crosses)))
ax.set_yticklabels(crosses, fontsize=10, fontweight="bold")
for i in range(len(crosses)):
    for j in range(len(cols)):
        val = mat[i, j]
        color = "white" if abs(val) > 0.50 else "black"
        ax.text(
            j,
            i,
            ann[i][j],
            ha="center",
            va="center",
            fontsize=8.5,
            color=color,
            fontweight="bold",
        )
cbar = fig.colorbar(im, ax=ax, shrink=0.85)
cbar.set_label("Stitched OOS Sharpe (1.0x E-table spreads)", fontsize=9)
ax.set_title(
    f"Project APEX Gate 3B — FX Crosses Best OOS Sharpe (N={summary['total_trials']} trials)",
    fontsize=12,
    fontweight="bold",
    pad=12,
)
plt.tight_layout()
plt.savefig(CHARTS_DIR / "fxx_oos_sharpe_heatmap.png", dpi=150)
plt.close()

# 2. Cost Stress Decay (1.0x -> 1.5x -> 2.0x -> 2.5x) on Exness Standard Cent
fig, axes = plt.subplots(1, 2, figsize=(12.5, 5.2), dpi=150, sharey=True)
mults = [1.0, 1.5, 2.0, 2.5]
for ax, hor, title in zip(
    axes,
    ["swing", "intraday"],
    ["Exness Cent — Swing (D1/H4)", "Exness Cent — Intraday (H1)"],
):
    for sym in crosses:
        r = next(
            (
                x
                for x in rows
                if x["symbol"] == sym
                and x["profile"] == "exness-standard-cent"
                and x["horizon"] == hor
            ),
            None,
        )
        if not r or r["oos_sr_1p5x"] is None:
            continue
        ys = [r["oos_sharpe"], r["oos_sr_1p5x"], r["oos_sr_2p0x"], r["oos_sr_2p5x"]]
        ax.plot(
            mults,
            ys,
            marker="o",
            linewidth=1.8,
            label=f"{sym} ({r['best_timeframe']} {r['family'][:7]})",
        )
    ax.axhline(0.0, color="black", linestyle="--", linewidth=1.0, alpha=0.7)
    ax.set_xticks(mults)
    ax.set_xticklabels(["1.0x", "1.5x", "2.0x", "2.5x"])
    ax.set_xlabel("Spread Stress Multiplier (vs Gate 2 E-Table)", fontsize=10)
    ax.set_title(title, fontsize=11, fontweight="bold")
    ax.grid(True, alpha=0.3)
    ax.legend(fontsize=7.5, loc="best", ncol=1)
axes[0].set_ylabel("Stitched OOS Sharpe Ratio", fontsize=10)
fig.suptitle(
    "FX Crosses Spread Stress Sensitivity (1.0x to 2.5x — No Tick-Spread Sidecars)",
    fontsize=12,
    fontweight="bold",
)
plt.tight_layout()
plt.savefig(CHARTS_DIR / "fxx_cost_stress_decay.png", dpi=150)
plt.close()

# 3. OOS vs Locked Holdout (2025-2026) Scatter for Nominated Configs
nom = [
    r for r in rows if r["holdout_evaluated"] and r["holdout_sharpe_1p0x"] is not None
]
fig, ax = plt.subplots(figsize=(8.8, 5.8), dpi=150)
if nom:
    for r in nom:
        color = "#1f77b4" if r["reopened"] else "#d62728"
        marker = "o" if r["profile"] == "exness-standard-cent" else "^"
        ax.scatter(
            r["oos_sharpe"],
            r["holdout_sharpe_1p0x"],
            c=color,
            marker=marker,
            s=75,
            alpha=0.85,
            edgecolors="black",
            linewidths=0.5,
        )
        p_tag = "C" if "cent" in r["profile"] else "S"
        ax.annotate(
            f"{r['symbol']} {r['best_timeframe']}({p_tag})",
            (r["oos_sharpe"], r["holdout_sharpe_1p0x"]),
            xytext=(4, 4),
            textcoords="offset points",
            fontsize=7.5,
        )
    ax.scatter([], [], c="#1f77b4", marker="o", s=65, label="REOPENED (Clean Holdout)")
    ax.scatter(
        [],
        [],
        c="#d62728",
        marker="o",
        s=65,
        label="Gate 3 Family (Partially Contaminated)",
    )
    ax.scatter([], [], c="gray", marker="o", s=65, label="Exness Cent (C)")
    ax.scatter([], [], c="gray", marker="^", s=65, label="Exness Standard (S)")
    ax.legend(fontsize=8.5, loc="lower left")
ax.axhline(0.0, color="black", linestyle="--", linewidth=0.9, alpha=0.6)
ax.axvline(0.0, color="black", linestyle="--", linewidth=0.9, alpha=0.6)
ax.set_xlabel("Development Stitched OOS Sharpe (1.0x)", fontsize=10)
ax.set_ylabel("Locked Holdout 2025–2026 Sharpe (1.0x)", fontsize=10)
ax.set_title(
    "FX Crosses: OOS vs One-Shot Locked Holdout (2025–2026)",
    fontsize=12,
    fontweight="bold",
)
ax.grid(True, alpha=0.3)
plt.tight_layout()
plt.savefig(CHARTS_DIR / "fxx_oos_vs_holdout.png", dpi=150)
plt.close()
print("Generated 3 PNG charts successfully")
