"""Generate 3 key equity-curve & diagnostic PNG figures for Gate 3 Specialist A."""

from __future__ import annotations

import json
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.dates as mdates
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

OUT_DIR = Path(__file__).resolve().parent
RES_DIR = OUT_DIR / "results"


def load_json(path: Path) -> dict:
    txt = path.read_text(encoding="utf-8")
    txt = (
        txt.replace("Infinity", "null")
        .replace("-Infinity", "null")
        .replace("NaN", "null")
    )
    return json.loads(txt)


def to_series(pts: list[dict]) -> tuple[pd.DatetimeIndex, np.ndarray]:
    ts = pd.to_datetime([p["ts"] for p in pts], utc=True)
    eq = np.array([float(p["equity"]) for p in pts], dtype=np.float64)
    return ts, eq


def main() -> None:
    plt.rcParams.update(
        {
            "figure.facecolor": "white",
            "axes.facecolor": "#fafafa",
            "axes.grid": True,
            "grid.alpha": 0.35,
            "font.size": 9.5,
        }
    )

    d1_eq = load_json(RES_DIR / "d1_equity_curves.json")
    t09_eq = load_json(RES_DIR / "t09_equity_curves.json")
    supp = load_json(RES_DIR / "supplemental.json")

    # ------------------------------------------------------------------
    # Figure 1: D1 Multi-Asset T02 vs Benchmarks (Cent) + DR-04 Overlay
    # ------------------------------------------------------------------
    fig, axes = plt.subplots(1, 2, figsize=(13.5, 5.0), dpi=150)

    ax = axes[0]
    for key, label, col, ls in [
        (
            "exness-standard-cent_t02_wf_oos",
            "T02 Multi-Horizon (Cent OOS)",
            "#1f77b4",
            "-",
        ),
        (
            "exness-standard-cent_t01_wf_oos",
            "T01 TSMOM Baseline (Cent OOS)",
            "#ff7f0e",
            "--",
        ),
        (
            "exness-standard-cent_t03_wf_oos",
            "T03 Hist-Mean Bench (Cent OOS)",
            "#2ca02c",
            ":",
        ),
        (
            "exness-standard_t02_wf_oos",
            "T02 Multi-Horizon (Std OOS, 20 tr)",
            "#d62728",
            "-.",
        ),
    ]:
        ts, eq = to_series(d1_eq[key])
        ax.plot(ts, eq, label=label, color=col, linestyle=ls, linewidth=1.6)
    ax.axhline(500.0, color="gray", linestyle="--", linewidth=0.8, alpha=0.7)
    ax.set_title("D1 Multi-Asset Walk-Forward OOS (2014–2024)", fontweight="bold")
    ax.set_ylabel("Equity (USD, $500 start)")
    ax.legend(loc="upper left", fontsize=8.2)
    ax.xaxis.set_major_formatter(mdates.DateFormatter("%Y"))

    ax = axes[1]
    for key, label, col, ls in [
        ("cent_t02_oos_unscaled", "T02 Unscaled (Cent, SR=+0.12)", "#1f77b4", "-"),
        (
            "cent_t02_oos_ewma_vol_10pct",
            "T02 + EWMA Vol 10% (Cent, SR=-0.22)",
            "#9467bd",
            "-",
        ),
    ]:
        ts, eq = to_series(d1_eq[key])
        ax.plot(ts, eq, label=label, color=col, linestyle=ls, linewidth=1.6)
    # Also overlay Holdout (2025-2026) rescaled to end of OOS? Better: plot Holdout in inset or right side
    ts_ho_u, eq_ho_u = to_series(d1_eq["exness-standard-cent_t02_holdout"])
    ts_ho_v, eq_ho_v = to_series(d1_eq["exness-standard-cent_t02_vol10_holdout"])
    ax.axvline(
        pd.Timestamp("2025-01-01", tz="UTC"),
        color="black",
        linestyle=":",
        linewidth=1.2,
        label="Locked Holdout (2025+)",
    )
    ax.plot(
        ts_ho_u,
        eq_ho_u,
        color="#1f77b4",
        linestyle="--",
        linewidth=1.4,
        label="Holdout Unscaled ($500 reset, -5.9%)",
    )
    ax.plot(
        ts_ho_v,
        eq_ho_v,
        color="#9467bd",
        linestyle="--",
        linewidth=1.4,
        label="Holdout EWMA 10% ($500 reset, -5.8%)",
    )
    ax.axhline(500.0, color="gray", linestyle="--", linewidth=0.8, alpha=0.7)
    ax.set_title(
        "DR-04 EWMA Vol-Scaling Overlay (Cent D1 + Holdout)", fontweight="bold"
    )
    ax.set_ylabel("Equity (USD)")
    ax.legend(loc="lower left", fontsize=7.8)
    ax.xaxis.set_major_formatter(mdates.DateFormatter("%Y"))

    fig.suptitle(
        "Project APEX Gate 3 — Specialist A: T02 Multi-Horizon Trend & DR-04 Overlay",
        fontsize=11.5,
        fontweight="bold",
    )
    fig.tight_layout()
    fig.savefig(OUT_DIR / "fig1_t02_d1_equity_and_dr04.png")
    plt.close(fig)

    # ------------------------------------------------------------------
    # Figure 2: D1 Single-Instrument Standalone T02 Contribution (20 syms)
    # ------------------------------------------------------------------
    cent_s = supp["single_instrument_d1_t02"]["exness-standard-cent"]
    rows = sorted(cent_s.items(), key=lambda kv: kv[1]["sharpe"])
    syms = [r[0] for r in rows]
    sharpes = [r[1]["sharpe"] for r in rows]
    colors = ["#2ca02c" if v > 0 else "#d62728" for v in sharpes]

    fig, ax = plt.subplots(figsize=(10.5, 5.8), dpi=150)
    y = np.arange(len(syms))
    ax.barh(y, sharpes, color=colors, alpha=0.85, edgecolor="#333333", linewidth=0.5)
    ax.axvline(0.0, color="black", linewidth=0.9)
    ax.set_yticks(y)
    ax.set_yticklabels(syms, fontsize=8.8)
    ax.set_xlabel(
        "Standalone OOS Sharpe Ratio (2014–2024, Exness Standard Cent, net of spreads + swaps)"
    )
    ax.set_title(
        "T02 Multi-Horizon Trend: Single-Instrument Standalone Contribution (20 Cent Instruments)",
        fontweight="bold",
    )
    for idx, val in enumerate(sharpes):
        offset = 0.02 if val >= 0 else -0.02
        ha = "left" if val >= 0 else "right"
        ax.text(val + offset, idx, f"{val:+.2f}", va="center", ha=ha, fontsize=8.0)
    ax.set_xlim(min(sharpes) - 0.15, max(sharpes) + 0.15)
    fig.tight_layout()
    fig.savefig(OUT_DIR / "fig2_t02_single_instrument_contrib.png")
    plt.close(fig)

    # ------------------------------------------------------------------
    # Figure 3: T09 BTC Donchian Ensemble (D1 / H4 / H1) OOS & Holdout
    # ------------------------------------------------------------------
    fig, axes = plt.subplots(1, 2, figsize=(13.5, 5.0), dpi=150)

    ax = axes[0]
    for tf, col, lbl in [
        ("D1", "#1f77b4", "T09 D1 L/S (SR=0.88, DD=4.7%)"),
        ("H4", "#ff7f0e", "T09 H4 L/S (SR=0.80, DD=7.4%)"),
        ("H1", "#2ca02c", "T09 H1 Long-Only (SR=1.12, DD=12.2%)"),
    ]:
        ts, eq = to_series(t09_eq[f"cent_t09_{tf}_oos"])
        ax.plot(ts, eq, label=lbl, color=col, linewidth=1.6)
    ax.axhline(500.0, color="gray", linestyle="--", linewidth=0.8)
    ax.set_title(
        "T09 BTC Donchian Walk-Forward OOS (2019–2024, Cent BTCUSDc)", fontweight="bold"
    )
    ax.set_ylabel("Equity (USD, $500 start)")
    ax.legend(loc="upper left", fontsize=8.5)
    ax.xaxis.set_major_formatter(mdates.DateFormatter("%Y"))

    ax = axes[1]
    for tf, col, lbl in [
        ("D1", "#1f77b4", "T09 D1 L/S (SR=+0.45, +3.0%, DD=4.0%)"),
        ("H4", "#ff7f0e", "T09 H4 L/S (SR=+0.86, +10.4%, DD=4.0%)"),
        ("H1", "#2ca02c", "T09 H1 Long-Only (SR=+0.38, +5.8%, DD=10.1%)"),
    ]:
        ts, eq = to_series(t09_eq[f"cent_t09_{tf}_holdout"])
        ax.plot(ts, eq, label=lbl, color=col, linewidth=1.6)
    ax.axhline(500.0, color="gray", linestyle="--", linewidth=0.8)
    ax.set_title(
        "T09 Locked Holdout (2025–2026 Bear Market: Spot BTC -48.0%)", fontweight="bold"
    )
    ax.set_ylabel("Equity (USD, $500 start)")
    ax.legend(loc="upper left", fontsize=8.5)
    ax.xaxis.set_major_formatter(mdates.DateFormatter("%Y-%m"))

    fig.suptitle(
        "Project APEX Gate 3 — Specialist A: T09 BTC Donchian Ensemble (Exness Standard Cent)",
        fontsize=11.5,
        fontweight="bold",
    )
    fig.tight_layout()
    fig.savefig(OUT_DIR / "fig3_t09_btc_donchian_equity.png")
    plt.close(fig)
    print("Generated all 3 PNG figures successfully.")


if __name__ == "__main__":
    main()
