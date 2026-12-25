"""Generate Gate 3 Specialist D equity curves and regime comparison charts + ledger audit."""

from __future__ import annotations

import json
from collections import Counter
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.dates as mdates
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

HERE = Path(__file__).resolve().parent
RES = HERE / "results"
PLOTS = HERE / "plots"
PLOTS.mkdir(exist_ok=True)

# 1. Audit trials_ledger.jsonl
splits = Counter()
strats = Counter()
total_lines = 0
with (HERE / "trials_ledger.jsonl").open() as f:
    for line in f:
        line = line.strip()
        if not line:
            continue
        total_lines += 1
        rec = json.loads(line)
        splits[rec.get("split", "unknown")] += 1
        strats[rec.get("strategy_name", "unknown")] += 1

print(f"Total trials in consolidated ledger: {total_lines}")
print("By split:", dict(splits))
print("By strategy:", dict(strats))

# Print skipped_by_reason summary for D1 and H4
print("\nSkipped by reason (BASE vs Q07):")
for base in ["T01", "BB_REV"]:
    for tf in ["D1", "H4", "H1"]:
        for prof in ["exness-standard", "exness-standard-cent"]:
            j = json.loads((RES / f"{base}_{tf}_{prof}.json").read_text())
            b_sk = j["benchmarks_oos"]["BASE"]["skipped_by_reason"]
            q7_sk = j["candidates"]["Q07"]["oos_metrics"]["skipped_by_reason"]
            print(f"  {base:6s} {tf} {prof:20s} | BASE={b_sk} | Q07={q7_sk}")

COLORS = {
    "BASE": "#1f2937",
    "T03": "#9ca3af",
    "Q07": "#2563eb",
    "Q01": "#dc2626",
    "Q02": "#16a34a",
}
LABELS = {
    "BASE": "Base (Unfiltered)",
    "T03": "T03 Benchmark",
    "Q07": "Q07 (ADX+Vol)",
    "Q01": "Q01 (Filtered HMM)",
    "Q02": "Q02 (Online Jump)",
}


def plot_panel(
    ax, base: str, tf: str, prof: str, title: str, show_t03: bool = True
) -> None:
    curves = json.loads((RES / f"{base}_{tf}_{prof}_curves.json").read_text())
    meta = json.loads((RES / f"{base}_{tf}_{prof}.json").read_text())
    keys = ["BASE", "Q07", "Q01", "Q02"] + (["T03"] if show_t03 else [])
    for k in keys:
        pts = curves.get(k, [])
        if not pts:
            continue
        # Subsample H4/H1 curves to <= 1500 points for crisp rendering
        step = max(1, len(pts) // 1500)
        pts_s = pts[::step]
        ts = pd.to_datetime([p["ts"] for p in pts_s])
        eq = np.array([p["eq"] for p in pts_s], dtype=float)
        if k in ("BASE", "T03"):
            sh = meta["benchmarks_oos"][k]["sharpe"]
        else:
            sh = meta["candidates"][k]["oos_metrics"]["sharpe"]
        lw = 1.8 if k != "T03" else 1.1
        ls = "--" if k in ("BASE", "T03") else "-"
        ax.plot(
            ts,
            eq,
            label=f"{LABELS[k]} (Sh={sh:+.2f})",
            color=COLORS[k],
            linewidth=lw,
            linestyle=ls,
            alpha=0.92,
        )
    ax.axhline(500.0, color="#d1d5db", linewidth=0.8, linestyle=":")
    ax.set_title(title, fontsize=10.5, fontweight="bold")
    ax.set_ylabel("Equity ($ USD)", fontsize=9)
    ax.grid(True, alpha=0.25)
    ax.legend(fontsize=7.8, loc="best", framealpha=0.85)
    ax.xaxis.set_major_locator(mdates.YearLocator(2))
    ax.xaxis.set_major_formatter(mdates.DateFormatter("%Y"))


# Plot 1: D1 Swing (2x2: T01 & BB_REV x Standard & Cent)
fig, axes = plt.subplots(2, 2, figsize=(13, 8.5), constrained_layout=True)
plot_panel(
    axes[0, 0], "T01", "D1", "exness-standard", "T01 Trend | D1 Swing | Exness Standard"
)
plot_panel(
    axes[0, 1],
    "T01",
    "D1",
    "exness-standard-cent",
    "T01 Trend | D1 Swing | Exness Standard Cent",
)
plot_panel(
    axes[1, 0],
    "BB_REV",
    "D1",
    "exness-standard",
    "BB_REV FX Reversion | D1 Swing | Exness Standard",
)
plot_panel(
    axes[1, 1],
    "BB_REV",
    "D1",
    "exness-standard-cent",
    "BB_REV FX Reversion | D1 Swing | Exness Standard Cent",
)
fig.suptitle(
    "Project APEX Gate 3 Specialist D — Stitched OOS Equity Curves (D1 Swing, 2013–2024)",
    fontsize=12.5,
    fontweight="bold",
)
fig.savefig(PLOTS / "equity_d1_swing.png", dpi=150)
plt.close(fig)

# Plot 2: H4 Swing & H1 Intraday on Exness Standard Cent (2x2)
fig, axes = plt.subplots(2, 2, figsize=(13, 8.5), constrained_layout=True)
plot_panel(
    axes[0, 0],
    "T01",
    "H4",
    "exness-standard-cent",
    "T01 Trend | H4 Swing | Exness Standard Cent",
    show_t03=False,
)
plot_panel(
    axes[0, 1],
    "BB_REV",
    "H4",
    "exness-standard-cent",
    "BB_REV FX Reversion | H4 Swing | Exness Standard Cent",
    show_t03=False,
)
plot_panel(
    axes[1, 0],
    "T01",
    "H1",
    "exness-standard-cent",
    "T01 Trend | H1 Intraday | Exness Standard Cent",
    show_t03=False,
)
plot_panel(
    axes[1, 1],
    "BB_REV",
    "H1",
    "exness-standard-cent",
    "BB_REV FX Reversion | H1 Intraday | Exness Standard Cent",
    show_t03=False,
)
fig.suptitle(
    "Project APEX Gate 3 Specialist D — H4 Swing & H1 Intraday OOS Equity (Exness Standard Cent)",
    fontsize=12.5,
    fontweight="bold",
)
fig.savefig(PLOTS / "equity_h4_h1_cent.png", dpi=150)
plt.close(fig)

# Plot 3: Delta OOS Sharpe vs Base & Regime-Switch Frequency across all 12 cells
cells = []
d_q07, d_q01, d_q02 = [], [], []
sw_q07, sw_q01, sw_q02 = [], [], []
for base in ["T01", "BB_REV"]:
    for tf in ["D1", "H4", "H1"]:
        for prof, pshort in [
            ("exness-standard", "Std"),
            ("exness-standard-cent", "Cent"),
        ]:
            j = json.loads((RES / f"{base}_{tf}_{prof}.json").read_text())
            bsh = j["benchmarks_oos"]["BASE"]["sharpe"]
            cells.append(f"{base}\n{tf} {pshort}")
            d_q07.append(j["candidates"]["Q07"]["oos_metrics"]["sharpe"] - bsh)
            d_q01.append(j["candidates"]["Q01"]["oos_metrics"]["sharpe"] - bsh)
            d_q02.append(j["candidates"]["Q02"]["oos_metrics"]["sharpe"] - bsh)
            sw_q07.append(
                j["candidates"]["Q07"]["oos_metrics"]["switches_per_100_bars"]
            )
            sw_q01.append(
                j["candidates"]["Q01"]["oos_metrics"]["switches_per_100_bars"]
            )
            sw_q02.append(
                j["candidates"]["Q02"]["oos_metrics"]["switches_per_100_bars"]
            )

fig, (ax1, ax2) = plt.subplots(2, 1, figsize=(13, 8.2), constrained_layout=True)
x = np.arange(len(cells))
w = 0.26
ax1.bar(x - w, d_q07, width=w, label="Q07 (ADX+Vol)", color=COLORS["Q07"])
ax1.bar(x, d_q01, width=w, label="Q01 (Filtered HMM)", color=COLORS["Q01"])
ax1.bar(x + w, d_q02, width=w, label="Q02 (Online Jump)", color=COLORS["Q02"])
ax1.axhline(0.0, color="#111827", linewidth=0.9)
ax1.set_xticks(x)
ax1.set_xticklabels(cells, fontsize=8.5)
ax1.set_ylabel("Delta OOS Sharpe (Filter - Base)", fontsize=9.5)
ax1.set_title(
    "A. OOS Sharpe Improvement Over Unfiltered Base Across All 12 (Base x Horizon x Profile) Cells",
    fontsize=10.5,
    fontweight="bold",
)
ax1.grid(True, axis="y", alpha=0.25)
ax1.legend(fontsize=8.5, loc="lower left")

ax2.bar(x - w, sw_q07, width=w, label="Q07 (ADX+Vol)", color=COLORS["Q07"])
ax2.bar(x, sw_q01, width=w, label="Q01 (Filtered HMM)", color=COLORS["Q01"])
ax2.bar(x + w, sw_q02, width=w, label="Q02 (Online Jump)", color=COLORS["Q02"])
ax2.set_xticks(x)
ax2.set_xticklabels(cells, fontsize=8.5)
ax2.set_ylabel("Regime Switches / 100 Bars", fontsize=9.5)
ax2.set_title(
    "B. Regime-Switch Frequency (Switches per 100 Symbol-Bars) — Q02 Jump Penalty Cuts Whipsaw 60–75%",
    fontsize=10.5,
    fontweight="bold",
)
ax2.grid(True, axis="y", alpha=0.25)
ax2.legend(fontsize=8.5, loc="upper right")

fig.suptitle(
    "Project APEX Gate 3 Specialist D — Regime Filter Value-Add & Whipsaw Comparison",
    fontsize=12.5,
    fontweight="bold",
)
fig.savefig(PLOTS / "regime_comparison_summary.png", dpi=150)
plt.close(fig)
print("\nGenerated 3 PNG plots successfully.")
