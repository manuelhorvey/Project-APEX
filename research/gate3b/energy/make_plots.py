"""Generate 3 publication-quality PNG figures for Project APEX Gate 3B — Energy."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

HERE = Path(__file__).resolve().parent
RESULTS_DIR = HERE / "results"


def plot_fig1_heatmap(summary: dict[str, Any]) -> None:
    """Fig 1: Development OOS Sharpe heatmap across strategy families x (instrument, profile, TF)."""
    cols = [
        ("BRENT", "exness-standard-cent", "D1", "BRENT\nCent D1"),
        ("BRENT", "exness-standard-cent", "H4", "BRENT\nCent H4"),
        ("BRENT", "exness-standard-cent", "H1", "BRENT\nCent H1"),
        ("BRENT", "exness-standard-cent", "M15", "BRENT\nCent M15"),
        ("BRENT", "exness-standard", "H1", "BRENT\nStd H1"),
        ("WTI", "exness-standard-cent", "D1", "WTI\nCent D1"),
        ("WTI", "exness-standard-cent", "H4", "WTI\nCent H4"),
        ("WTI", "exness-standard-cent", "H1", "WTI\nCent H1"),
        ("WTI", "exness-standard-cent", "M15", "WTI\nCent M15"),
        ("WTI", "exness-standard", "H1", "WTI\nStd H1"),
    ]
    families = [
        "T01_TSMOM",
        "T02_MULTI_HORIZON",
        "T09_DONCHIAN",
        "R09_ZSCORE_REV",
        "BOLLINGER_REV",
        "REOPENED_SESSION_BO",
        "REOPENED_VOL_SQUEEZE",
        "REOPENED_MA_CROSS",
        "REOPENED_ROC_TREND",
        "REOPENED_EIA_INVENTORY",
        "REOPENED_ENERGY_SEASONALITY",
    ]
    fam_labels = [
        "T01 TSMOM",
        "T02 Multi-Horizon",
        "T09 Donchian",
        "R09 Z-Score Rev",
        "Bollinger Rev",
        "Session BO [R]",
        "Vol Squeeze [R]",
        "MA Cross [R]",
        "ROC + Trend [R]",
        "EIA Inventory [R]",
        "Energy Seasonality [R]",
    ]

    mat = np.full((len(families), len(cols)), np.nan)
    tr_mat = np.zeros((len(families), len(cols)), dtype=int)

    for j, (sym, prof, tf, _lbl) in enumerate(cols):
        p = RESULTS_DIR / f"dev_{sym}_{prof}_{tf}.json"
        if not p.exists():
            continue
        cell = json.loads(p.read_text(encoding="utf-8"))
        fmap = {f["family"]: f["oos_metrics"] for f in cell.get("families", [])}
        for i, fam in enumerate(families):
            if fam in fmap:
                mat[i, j] = float(fmap[fam]["sharpe"])
                tr_mat[i, j] = int(fmap[fam]["trade_count"])

    fig, ax = plt.subplots(figsize=(13, 6.8), dpi=150)
    cmap = plt.cm.RdYlGn.copy()
    cmap.set_bad(color="#ececec")
    im = ax.imshow(
        np.clip(mat, -1.5, 1.0), cmap=cmap, aspect="auto", vmin=-1.2, vmax=0.8
    )

    ax.set_xticks(range(len(cols)))
    ax.set_xticklabels([c[3] for c in cols], fontsize=8.5, fontweight="bold")
    ax.set_yticks(range(len(families)))
    ax.set_yticklabels(fam_labels, fontsize=9)

    for i in range(len(families)):
        for j in range(len(cols)):
            val = mat[i, j]
            if np.isnan(val):
                ax.text(
                    j, i, "—", ha="center", va="center", color="#999999", fontsize=8
                )
            else:
                txt = f"{val:+.2f}\n({tr_mat[i, j]})"
                color = "black" if -0.55 < val < 0.55 else "white"
                ax.text(
                    j,
                    i,
                    txt,
                    ha="center",
                    va="center",
                    color=color,
                    fontsize=7.5,
                    fontweight="bold" if val >= 0.20 else "normal",
                )

    cbar = fig.colorbar(im, ax=ax, shrink=0.85, pad=0.02)
    cbar.set_label("Walk-Forward Stitched OOS Annualized Sharpe", fontsize=9)
    ax.set_title(
        "Project APEX Gate 3B — Energy Strategy Discovery OOS Sharpe (Trade Count in Parentheses)\n"
        "[R] = REOPENED hypothesis | Standard D1 (WTI/BRENT/NATGAS) = 0 trades (100% blocked by min lot)",
        fontsize=11,
        fontweight="bold",
        pad=12,
    )
    plt.tight_layout()
    fig.savefig(HERE / "fig1_energy_oos_heatmap.png", dpi=150)
    plt.close(fig)


def plot_fig2_equity_curves(summary: dict[str, Any], eq_store: dict[str, Any]) -> None:
    """Fig 2: Stitched OOS + One-Shot Holdout equity curves for top nominated Energy strategies."""
    preferred = [
        "WTI_exness-standard-cent_D1_T09_DONCHIAN",
        "BRENT_exness-standard-cent_D1_REOPENED_ENERGY_SEASONALITY",
        "WTI_exness-standard_H1_T01_TSMOM",
        "BRENT_exness-standard_H1_T09_DONCHIAN",
    ]
    keys = [k for k in preferred if k in eq_store] or list(eq_store.keys())[:4]
    if not keys:
        return
    n = len(keys)
    fig, axes = plt.subplots(
        n, 2, figsize=(13, 3.1 * n), dpi=150, gridspec_kw={"width_ratios": [2.2, 1.0]}
    )
    if n == 1:
        axes = np.array([axes])

    for idx, key in enumerate(keys):
        rec = eq_store[key]
        oos_pts = rec.get("oos_stitched", [])
        ho_pts = rec.get("holdout", [])

        ax_oos = axes[idx, 0]
        if oos_pts:
            ts = pd.to_datetime([p["ts"] for p in oos_pts], utc=True)
            vals = [p["equity_usd"] for p in oos_pts]
            ax_oos.plot(ts, vals, color="#1f77b4", lw=1.6, label="Stitched WF OOS")
            ax_oos.axhline(500.0, color="#666666", ls="--", lw=0.8)
            ax_oos.fill_between(
                ts,
                500.0,
                vals,
                where=[v >= 500 for v in vals],
                color="#2ca02c",
                alpha=0.12,
            )
            ax_oos.fill_between(
                ts,
                500.0,
                vals,
                where=[v < 500 for v in vals],
                color="#d62728",
                alpha=0.12,
            )
        ax_oos.set_title(
            f"{key} — Development Stitched OOS", fontsize=9.5, fontweight="bold"
        )
        ax_oos.set_ylabel("Equity ($)")
        ax_oos.grid(alpha=0.25)

        ax_ho = axes[idx, 1]
        if ho_pts:
            ts_h = pd.to_datetime([p["ts"] for p in ho_pts], utc=True)
            vals_h = [p["equity_usd"] for p in ho_pts]
            ax_ho.plot(ts_h, vals_h, color="#ff7f0e", lw=1.6, label="2025-2026 Holdout")
            ax_ho.axhline(500.0, color="#666666", ls="--", lw=0.8)
        ax_ho.set_title("One-Shot Holdout (2025-2026)", fontsize=9.5, fontweight="bold")
        ax_ho.grid(alpha=0.25)

    fig.suptitle(
        "Project APEX Gate 3B — Energy Top Nominated Strategies: OOS & Holdout Equity Curves",
        fontsize=11.5,
        fontweight="bold",
        y=0.995,
    )
    plt.tight_layout()
    fig.savefig(HERE / "fig2_energy_equity_curves.png", dpi=150)
    plt.close(fig)


def plot_fig3_feasibility_and_costs(summary: dict[str, Any]) -> None:
    """Fig 3: Left = Skip rate % (Cent vs Standard across TFs); Right = 1.0x/1.5x/2.0x Cost Sensitivity."""
    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(13, 5.0), dpi=150)

    # Panel A: Execution Feasibility (% of signals executed vs skipped) across TFs
    labels = [
        "BRENT\nD1",
        "BRENT\nH4",
        "BRENT\nH1",
        "BRENT\nM15",
        "WTI\nD1",
        "WTI\nH4",
        "WTI\nH1",
        "WTI\nM15",
        "NATGAS\nD1",
    ]
    cent_exec, std_exec = [], []
    for lbl in labels:
        sym, tf = lbl.split("\n")
        for prof, arr in [
            ("exness-standard-cent", cent_exec),
            ("exness-standard", std_exec),
        ]:
            p = RESULTS_DIR / f"dev_{sym}_{prof}_{tf}.json"
            if not p.exists():
                arr.append(0.0)
                continue
            cell = json.loads(p.read_text(encoding="utf-8"))
            if not cell.get("offered", True):
                arr.append(0.0)
                continue
            tr = sum(f["oos_metrics"]["trade_count"] for f in cell.get("families", []))
            sk = sum(
                f["oos_metrics"]["skipped_total"] for f in cell.get("families", [])
            )
            arr.append(100.0 * tr / (tr + sk) if (tr + sk) > 0 else 0.0)

    x = np.arange(len(labels))
    w = 0.36
    ax1.bar(x - w / 2, cent_exec, w, label="Exness Standard Cent", color="#2ca02c")
    ax1.bar(x + w / 2, std_exec, w, label="Exness Standard", color="#d62728")
    ax1.set_xticks(x)
    ax1.set_xticklabels(labels, fontsize=8)
    ax1.set_ylim(0, 112)
    ax1.set_ylabel("Signals Executed (%)")
    ax1.set_title(
        "Execution Feasibility (USD 500 Account, 1% = USD 5 Risk)\nCent vs Standard across Timeframes",
        fontsize=10,
        fontweight="bold",
    )
    ax1.legend(fontsize=8.5)
    ax1.grid(axis="y", alpha=0.25)

    # Panel B: Cost sensitivity (1.0x / 1.5x / 2.0x) of top nominated candidates
    nom_labels, s10, s15, s20 = [], [], [], []
    for sym in ("WTI", "BRENT"):
        for prof in ("exness-standard-cent", "exness-standard"):
            for horiz in ("swing", "intraday"):
                noms = summary["instruments"][sym]["profiles"][prof][horiz].get(
                    "nominated", []
                )
                if noms:
                    b = noms[0]
                    short_prof = "Cent" if "cent" in prof else "Std"
                    nom_labels.append(
                        f"{sym} {short_prof}\n{b['timeframe']} {b['family'].replace('REOPENED_', '')[:12]}"
                    )
                    cs = b["cost_sensitivity_oos"]
                    s10.append(float(cs["1.0x"]["sharpe"]))
                    s15.append(float(cs["1.5x"]["sharpe"]))
                    s20.append(float(cs["2.0x"]["sharpe"]))

    if nom_labels:
        x2 = np.arange(len(nom_labels))
        w2 = 0.25
        ax2.bar(x2 - w2, s10, w2, label="1.0x spread", color="#1f77b4")
        ax2.bar(x2, s15, w2, label="1.5x spread", color="#ff7f0e")
        ax2.bar(x2 + w2, s20, w2, label="2.0x spread", color="#d62728")
        ax2.axhline(0.0, color="black", lw=0.8)
        ax2.set_xticks(x2)
        ax2.set_xticklabels(nom_labels, fontsize=7.5)
        ax2.set_ylabel("OOS Annualized Sharpe")
        ax2.set_title(
            "Cost Stress Sensitivity (1.0x / 1.5x / 2.0x)\nTop Nominated Energy Candidates",
            fontsize=10,
            fontweight="bold",
        )
        ax2.legend(fontsize=8.5)
        ax2.grid(axis="y", alpha=0.25)

    plt.tight_layout()
    fig.savefig(HERE / "fig3_energy_feasibility_and_costs.png", dpi=150)
    plt.close(fig)


def main() -> None:
    summary = json.loads((RESULTS_DIR / "summary.json").read_text(encoding="utf-8"))
    eq_store = json.loads(
        (RESULTS_DIR / "equity_curves.json").read_text(encoding="utf-8")
    )
    plot_fig1_heatmap(summary)
    plot_fig2_equity_curves(summary, eq_store)
    plot_fig3_feasibility_and_costs(summary)
    print("Generated fig1, fig2, fig3 PNGs.", flush=True)


if __name__ == "__main__":
    main()
