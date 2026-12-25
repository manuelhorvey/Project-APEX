"""Generate 3 diagnostic PNG charts for Project APEX Gate 3B Metals."""

from __future__ import annotations

import json
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

from common import PLOTS_DIR, RESULTS_DIR

PLOTS_DIR.mkdir(parents=True, exist_ok=True)


def plot_feasibility_and_heatmap() -> None:
    feas = json.loads((RESULTS_DIR / "feasibility.json").read_text())
    fdf = pd.DataFrame(feas)

    fig, axes = plt.subplots(1, 2, figsize=(15, 5.5), dpi=150)

    # Panel 1: Exness Standard min-lot blocking (% of bars where 1.5xATR risk > $5)
    std = fdf[fdf["profile"] == "exness-standard"]
    tfs = ["D1", "H4", "H1", "M15"]
    x = np.arange(len(tfs))
    w = 0.35
    xau_b = [
        float(
            std[(std["symbol"] == "XAUUSD") & (std["timeframe"] == tf)][
                "pct_bars_blocked_15atr"
            ].iloc[0]
        )
        for tf in tfs
    ]
    xag_b = [
        float(
            std[(std["symbol"] == "XAGUSD") & (std["timeframe"] == tf)][
                "pct_bars_blocked_15atr"
            ].iloc[0]
        )
        for tf in tfs
    ]

    b1 = axes[0].bar(
        x - w / 2,
        xau_b,
        w,
        label="XAUUSD (100 oz, min=1 oz)",
        color="#D4AF37",
        edgecolor="#333",
    )
    b2 = axes[0].bar(
        x + w / 2,
        xag_b,
        w,
        label="XAGUSD (5,000 oz, min=50 oz)",
        color="#9CA3AF",
        edgecolor="#333",
    )
    for bars in (b1, b2):
        for bar in bars:
            h = bar.get_height()
            axes[0].text(
                bar.get_x() + bar.get_width() / 2,
                h + 1.5,
                f"{h:.0f}%",
                ha="center",
                va="bottom",
                fontsize=8.5,
                fontweight="bold",
            )
    axes[0].set_xticks(x)
    axes[0].set_xticklabels(tfs)
    axes[0].set_ylim(0, 114)
    axes[0].set_ylabel("% of Dev Bars Blocked (1.5×ATR Risk > $5)")
    axes[0].set_title("Exness Standard Min-Lot Blocking (Cent = 0% across all TFs)")
    axes[0].legend(loc="upper right", fontsize=8.5)
    axes[0].grid(axis="y", alpha=0.3)

    # Panel 2: Best Dev OOS Sharpe by Strategy Family x (Metal, TF) on Cent
    fams = [
        "T01_TSMOM",
        "T02_MULTI_TREND",
        "T09_DONCHIAN",
        "R09_REVERSION",
        "SB01_SESSION_BO",
        "VS01_VOL_SQUEEZE",
        "MA01_EMA_CROSS",
        "MT01_ROC_TREND",
    ]
    cols = [("XAUUSD", tf) for tf in tfs] + [("XAGUSD", tf) for tf in tfs]
    mat = np.full((len(fams), len(cols)), np.nan)

    for j, (sym, tf) in enumerate(cols):
        p = RESULTS_DIR / f"dev_{sym}_{tf}_exness-standard-cent.json"
        if not p.exists():
            continue
        d = json.loads(p.read_text())
        for i, fam in enumerate(fams):
            fam_trials = [
                t
                for t in d.get("all_trials", [])
                if t["family"] == fam and t["trade_count"] >= 15
            ]
            if fam_trials:
                mat[i, j] = max(float(t["sharpe"]) for t in fam_trials)

    im = axes[1].imshow(mat, cmap="RdYlGn", vmin=-1.0, vmax=0.8, aspect="auto")
    axes[1].set_xticks(range(len(cols)))
    axes[1].set_xticklabels([f"{s[:3]}\n{tf}" for s, tf in cols], fontsize=8)
    axes[1].set_yticks(range(len(fams)))
    axes[1].set_yticklabels([f.replace("_", " ") for f in fams], fontsize=8)
    axes[1].set_title(
        "Best Dev OOS Sharpe by Family (Exness Standard Cent, 1.0x Costs)"
    )
    for i in range(len(fams)):
        for j in range(len(cols)):
            v = mat[i, j]
            if np.isfinite(v):
                axes[1].text(
                    j,
                    i,
                    f"{v:+.2f}",
                    ha="center",
                    va="center",
                    fontsize=7.5,
                    color="black" if -0.5 < v < 0.55 else "white",
                )
            else:
                axes[1].text(
                    j, i, "—", ha="center", va="center", fontsize=8, color="#666"
                )
    fig.colorbar(im, ax=axes[1], fraction=0.046, pad=0.04, label="Dev OOS Sharpe")

    plt.tight_layout()
    plt.savefig(PLOTS_DIR / "metals_feasibility_and_sharpe_heatmap.png")
    plt.close(fig)


def plot_gsr_filter_impact() -> None:
    rows = []
    for sym in ["XAUUSD", "XAGUSD"]:
        for tf in ["D1", "H4", "H1"]:
            p = RESULTS_DIR / f"dev_{sym}_{tf}_exness-standard-cent.json"
            if not p.exists():
                continue
            d = json.loads(p.read_text())
            for g in d.get("gsr_study", []):
                rows.append(
                    {
                        "label": f"{sym[:3]} {tf} {g['base_config_id'].split('_')[0]}",
                        "mode": g["gsr_mode"],
                        "base_sr": float(g["base_sharpe"]),
                        "gsr_sr": float(g["gsr_sharpe"]),
                        "delta": float(g["delta_sharpe"]),
                        "sym": sym,
                    }
                )
    if not rows:
        return
    gdf = pd.DataFrame(rows)
    fig, axes = plt.subplots(1, 2, figsize=(14, 5.2), dpi=150)

    for ax, sym in zip(axes, ["XAUUSD", "XAGUSD"]):
        sub = gdf[gdf["sym"] == sym]
        piv = sub.pivot_table(
            index="label", columns="mode", values="delta", aggfunc="mean"
        )
        y = np.arange(len(piv))
        h = 0.36
        if "gsr_confirm" in piv.columns:
            ax.barh(
                y - h / 2,
                piv["gsr_confirm"],
                h,
                label="gsr_confirm (GSR vs EMA20)",
                color="#2563EB",
            )
        if "metal_agree" in piv.columns:
            ax.barh(
                y + h / 2,
                piv["metal_agree"],
                h,
                label="metal_agree (Both >/< EMA50)",
                color="#059669",
            )
        ax.axvline(0.0, color="#111", linewidth=0.9)
        ax.set_yticks(y)
        ax.set_yticklabels(piv.index, fontsize=8)
        ax.set_xlabel("Δ Dev OOS Sharpe (Filtered − Unfiltered)")
        ax.set_title(f"{sym}: Gold–Silver Cross-Metal Filter Impact (Cent)")
        ax.legend(fontsize=8)
        ax.grid(axis="x", alpha=0.3)

    plt.tight_layout()
    plt.savefig(PLOTS_DIR / "metals_gsr_filter_impact.png")
    plt.close(fig)


def plot_holdout_equity() -> None:
    ho_path = RESULTS_DIR / "holdout_summary.json"
    if not ho_path.exists():
        return
    hos = json.loads(ho_path.read_text())
    fig, axes = plt.subplots(1, 2, figsize=(14, 5.2), dpi=150)

    for ax, sym in zip(axes, ["XAUUSD", "XAGUSD"]):
        sub = [h for h in hos if h["symbol"] == sym and h.get("equity_daily")]
        for h in sub:
            pts = h["equity_daily"]
            dates = pd.to_datetime([p["ts"] for p in pts])
            eq = [p["equity"] for p in pts]
            m = h["metrics"]
            lbl = (
                f"{h['timeframe']} {'Cent' if 'cent' in h['profile'] else 'Std'} | {h['config_id']} "
                f"({h['holdout_status'][:5]}) | SR={m.get('sharpe', 0):+.2f}, {m.get('total_return', 0) * 100:+.1f}%"
            )
            ax.plot(dates, eq, linewidth=1.6, label=lbl)
        ax.axhline(
            500.0, color="#555", linestyle="--", linewidth=0.9, label="Flat ($500)"
        )
        ax.set_title(f"{sym} Locked Holdout Equity (2025-01-01 → 2026-11)")
        ax.set_ylabel("Equity (USD)")
        ax.legend(fontsize=7.2, loc="best")
        ax.grid(alpha=0.3)

    plt.tight_layout()
    plt.savefig(PLOTS_DIR / "metals_holdout_equity_curves.png")
    plt.close(fig)


if __name__ == "__main__":
    plot_feasibility_and_heatmap()
    plot_gsr_filter_impact()
    plot_holdout_equity()
    print("Generated 3 PNG plots in", PLOTS_DIR)
