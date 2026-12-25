"""Stage 3: Generate 3 publication-quality PNG charts for Gate 3C selection comparison."""

from __future__ import annotations

import json
import math
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import matplotlib.dates as mdates
import numpy as np
import pandas as pd

OUT_DIR = Path(__file__).resolve().parent
RES_DIR = OUT_DIR / "results"
PLOT_DIR = OUT_DIR / "plots"
PLOT_DIR.mkdir(parents=True, exist_ok=True)


def main() -> None:
    sel = json.loads((RES_DIR / "selection_results.json").read_text(encoding="utf-8"))
    curves = json.loads(
        (RES_DIR / "equity_curves_cent.json").read_text(encoding="utf-8")
    )
    pbo = json.loads((RES_DIR / "pbo_cscv.json").read_text(encoding="utf-8"))
    timelines = json.loads(
        (RES_DIR / "selected_timeline_cent.json").read_text(encoding="utf-8")
    )

    plt.rcParams.update({"font.size": 9.5, "axes.grid": True, "grid.alpha": 0.25})

    # === PLOT 1: Equity Curves & Underwater Drawdowns (Cent, Breaker ON) ===
    fig, (ax1, ax2) = plt.subplots(
        2, 1, figsize=(12, 7.5), sharex=True, gridspec_kw={"height_ratios": [2.2, 1.0]}
    )
    show_methods = [
        ("M6_EQUAL_WEIGHT", "M6 Equal-Weight (SR 0.97)", "#1f77b4", 2.2, "-"),
        ("M3_BMA_SKEPTICAL", "M3 BMA Skeptical (SR 0.97)", "#2ca02c", 2.0, "-"),
        (
            "M4_BANDIT_THOMPSON",
            "M4 Thompson Bandit-50 (SR 0.89, DD 13%)",
            "#9467bd",
            2.0,
            "-",
        ),
        ("M1_STATIC_BEST", "M1 Static Best WF (SR 0.82)", "#ff7f0e", 1.6, "--"),
        ("M2_PERF_WEIGHTED", "M2 Perf-Weighted (SR 0.90, DD 31%)", "#d62728", 1.5, ":"),
        ("B1a_BTC_T09_H4", "B1a BTC T09 H4 Alone (SR 0.79)", "#17becf", 1.6, "-."),
        ("B2_BUY_AND_HOLD", "B2 Equal-Weight B&H (SR 0.95)", "#7f7f7f", 1.4, "--"),
    ]
    ho_dt = pd.Timestamp("2025-01-01")
    for key, label, color, lw, ls in show_methods:
        if key not in curves:
            continue
        dt = pd.to_datetime(curves[key]["dates"])
        r = np.array(curves[key]["daily_returns"], dtype=float)
        eq = 500.0 * np.cumprod(1.0 + r)
        peak = np.maximum.accumulate(eq)
        dd = -(peak - eq) / np.where(peak > 0, peak, 1.0) * 100.0
        ax1.plot(dt, eq, label=label, color=color, linewidth=lw, linestyle=ls)
        ax2.plot(
            dt, dd, color=color, linewidth=max(1.0, lw - 0.3), linestyle=ls, alpha=0.9
        )

    for ax in (ax1, ax2):
        ax.axvline(ho_dt, color="#b22222", linestyle="--", linewidth=1.3)
        ax.axvspan(ho_dt, pd.Timestamp("2026-11-15"), color="#ffcccc", alpha=0.22)
    ax1.text(
        pd.Timestamp("2025-01-20"),
        ax1.get_ylim()[1] * 0.93,
        "CONTAMINATED\nHoldout (2025–26)",
        color="#8b0000",
        fontsize=8.5,
        fontweight="bold",
    )
    ax1.set_title(
        "Project APEX Gate 3C — Strategy Selection Equity Curves (Exness Standard Cent, Owner Limits + Rolling Breaker ON)",
        fontweight="bold",
    )
    ax1.set_ylabel("Portfolio Equity (USD, start $500)")
    ax1.legend(loc="upper left", ncol=2, fontsize=8.5, framealpha=0.9)
    ax2.axhline(
        -20.0, color="red", linestyle=":", linewidth=1.0, label="20% Max DD Ceiling"
    )
    ax2.set_ylabel("Drawdown (%)")
    ax2.set_xlabel("Date (UTC)")
    ax2.xaxis.set_major_locator(mdates.YearLocator())
    ax2.xaxis.set_major_formatter(mdates.DateFormatter("%Y"))
    fig.tight_layout()
    fig.savefig(PLOT_DIR / "01_equity_curves_cent.png", dpi=150)
    plt.close(fig)

    # === PLOT 2: Risk-Return Scatter + CSCV PBO Summary ===
    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(13, 5.2))
    cent_rows = [
        r
        for r in sel["runs"]
        if r["profile"] == "exness-standard-cent"
        and r["breaker_enabled"]
        and (
            r["hysteresis"] == 0.15
            or r["method"]
            in ("M2_PERF_WEIGHTED", "M3_BMA_SKEPTICAL", "M6_EQUAL_WEIGHT")
            or r["method"].startswith("B")
        )
        and r["method"] != "B3_FLAT_CASH"
    ]
    for r in cent_rows:
        dm = r["dev_oos_2019_2024"]
        is_bm = r["method"].startswith("B")
        col = (
            "#7f7f7f"
            if is_bm
            else (
                "#1f77b4"
                if r["method"] == "M6_EQUAL_WEIGHT"
                else (
                    "#2ca02c"
                    if r["method"] == "M3_BMA_SKEPTICAL"
                    else (
                        "#9467bd" if r["method"] == "M4_BANDIT_THOMPSON" else "#e67e22"
                    )
                )
            )
        )
        mk = "s" if is_bm else "o"
        ax1.scatter(
            dm["max_dd"] * 100.0,
            dm["sharpe"],
            s=max(40, dm["calmar"] * 140),
            color=col,
            marker=mk,
            alpha=0.88,
            edgecolors="black",
            linewidths=0.6,
        )
        short_lbl = (
            r["method"]
            .replace("_", " ")
            .replace("BANDIT THOMPSON", "Bandit-50")
            .replace("BANDIT SINGLE", "Bandit-1*")
        )
        ax1.annotate(
            short_lbl, (dm["max_dd"] * 100.0 + 0.4, dm["sharpe"] + 0.015), fontsize=7.8
        )

    ax1.axvline(
        20.0, color="red", linestyle="--", linewidth=1.1, label="20% Max DD Ceiling"
    )
    ax1.axhline(
        0.97,
        color="#1f77b4",
        linestyle=":",
        linewidth=1.1,
        label="M6 Equal-Weight SR (0.97)",
    )
    ax1.set_xlabel("Development OOS Max Drawdown (%) [2019–2024]")
    ax1.set_ylabel("Development OOS Annualized Sharpe")
    ax1.set_title(
        "Dev OOS Sharpe vs Max DD (Cent, Breaker ON)\n(*Bandit-1 seed-42 outlier: 10-seed mean SR = 0.71)",
        fontweight="bold",
    )
    ax1.legend(loc="lower right", fontsize=8)

    # Right panel: CSCV PBO bar comparison across config pools
    pools = [
        "Cent\n(Breaker ON, M=13)",
        "Cent\n(All Configs, M=26)",
        "Standard FX\n(Breaker ON, M=13)",
    ]
    pbo_vals = [
        pbo["cent_breaker_on"]["pbo"] * 100.0,
        pbo["cent_all_configs"]["pbo"] * 100.0,
        pbo["standard_breaker_on"]["pbo"] * 100.0,
    ]
    colors_pbo = ["#d62728" if v >= 50 else "#2ca02c" for v in pbo_vals]
    bars = ax2.bar(
        pools, pbo_vals, color=colors_pbo, alpha=0.82, edgecolor="black", width=0.55
    )
    ax2.axhline(
        50.0,
        color="black",
        linestyle="--",
        linewidth=1.2,
        label="50% Overfitting Threshold (PLAN.md)",
    )
    for b, v in zip(bars, pbo_vals):
        ax2.text(
            b.get_x() + b.get_width() / 2.0,
            v + 2.0,
            f"{v:.1f}%",
            ha="center",
            fontweight="bold",
            fontsize=10,
        )
    ax2.set_ylim(0, 95)
    ax2.set_ylabel("Probability of Backtest Overfitting — PBO (%)")
    ax2.set_title(
        "CSCV PBO (S=12 Blocks, 924 Exact Partitions)\nCent Selection Pool Shows 72.8% Overfitting Risk",
        fontweight="bold",
    )
    ax2.legend(loc="upper right", fontsize=8.5)
    fig.tight_layout()
    fig.savefig(PLOT_DIR / "02_method_comparison_and_pbo.png", dpi=150)
    plt.close(fig)

    # === PLOT 3: Per-Instrument Selected Strategy Over Time (M3 BMA vs M1 Static Best) ===
    instruments = [
        "BTCUSD",
        "XAUUSD",
        "NZDJPY",
        "USDJPY",
        "GBPJPY",
        "EURJPY",
        "GBPUSD",
        "BRENT",
        "WTI",
    ]
    fig, axes = plt.subplots(2, 1, figsize=(13.5, 6.8), sharex=True)
    for ax, tkey, title in [
        (
            axes[0],
            "M3_BMA_SKEPTICAL_h0.0",
            "M3 Bayesian Model Averaging (Skeptical Prior) — Top Selected Candidate per Instrument",
        ),
        (
            axes[1],
            "M1_STATIC_BEST_h0.15",
            "M1 Static Best (Nested WF, Hysteresis ΔSR=0.15) — Selected Candidate per Instrument",
        ),
    ]:
        tl = timelines[tkey]
        q_dates = sorted(tl.keys())
        # Map each instrument's choices to integer codes: 0 = NO_TRADE, 1..4 = candidate index
        mat = np.zeros((len(instruments), len(q_dates)), dtype=int)
        text_grid: list[list[str]] = []
        for i, inst in enumerate(instruments):
            seen_cands: list[str] = []
            row_txt = []
            for j, qd in enumerate(q_dates):
                ch = tl[qd].get(inst, "NO_TRADE")
                if ch == "NO_TRADE":
                    mat[i, j] = 0
                    row_txt.append("OFF")
                else:
                    if ch not in seen_cands:
                        seen_cands.append(ch)
                    mat[i, j] = seen_cands.index(ch) + 1
                    short = (
                        ch.replace(inst + "_", "")
                        .replace("BTC_", "")
                        .replace("XAU_", "")
                    )
                    short = (
                        short.replace("VOLEXP_EXITS_H4", "VEXP")
                        .replace("ROC_EXITS_H4", "ROC")
                        .replace("T01_GSR_FIX_H4", "GSR")
                        .replace("ORBLON_M15", "LON")
                        .replace("ORBASIA_M15", "ASIA")
                        .replace("CARRY_H4", "CRY")
                        .replace("SEAS_D1", "SEAS")
                        .replace("SQZ_H4", "SQZ")
                        .replace("_H4", "")
                        .replace("_D1", "")
                    )
                    row_txt.append(short[:5])
            text_grid.append(row_txt)

        cmap = plt.colormaps["Pastel1"].resampled(5)
        ax.imshow(mat, aspect="auto", cmap=cmap, vmin=0, vmax=4)
        for i in range(len(instruments)):
            for j in range(len(q_dates)):
                col_t = "#777777" if text_grid[i][j] == "OFF" else "#111111"
                ax.text(
                    j,
                    i,
                    text_grid[i][j],
                    ha="center",
                    va="center",
                    fontsize=6.5,
                    color=col_t,
                    fontweight=("normal" if text_grid[i][j] == "OFF" else "bold"),
                )
        # Vertical line separating Dev OOS (24 quarters) from CONTAMINATED Holdout (8 quarters)
        ho_idx = next(
            (idx for idx, qd in enumerate(q_dates) if qd >= "2025-01-01"), len(q_dates)
        )
        ax.axvline(ho_idx - 0.5, color="#b22222", linewidth=2.0, linestyle="--")
        ax.set_yticks(range(len(instruments)))
        ax.set_yticklabels(instruments, fontsize=8.5)
        ax.set_title(title, fontweight="bold", fontsize=10)
        if ax is axes[1]:
            ax.set_xticks(range(len(q_dates)))
            ax.set_xticklabels(
                [d[:7] for d in q_dates], rotation=60, ha="right", fontsize=7.5
            )
            ax.set_xlabel(
                "Quarterly Decision Date (Red line = 2025-01-01 CONTAMINATED Holdout Start)"
            )

    fig.tight_layout()
    fig.savefig(PLOT_DIR / "03_selected_timeline_cent.png", dpi=150)
    plt.close(fig)
    print("Saved 3 PNG plots to", PLOT_DIR)


if __name__ == "__main__":
    main()
