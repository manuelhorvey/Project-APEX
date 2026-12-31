#!/usr/bin/env python3
"""Run the APEX demo-portfolio Monte Carlo and write summary JSON files."""

from __future__ import annotations

import argparse
import json
import math
import sys
import time
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
import monte_carlo_lib as mc


def thresholds(df: pd.DataFrame, taken_per_year: float) -> dict:
    """Demo-evidence thresholds.

    Portfolio level: per-trade R of trades the portfolio actually takes is not
    stored, so use the pooled window R distribution weighted by book frequency
    as an approximation, plus the realized mean R of taken trades from the MC.
    """
    out = {}
    R = df.R.to_numpy()
    sd = float(R.std())
    mu = float(R.mean())
    out["pooled_signal_R_mean"] = mu
    out["pooled_signal_R_sd"] = sd
    # trades per horizon from MC taken count
    for days in (30, 60, 90):
        n = taken_per_year * days / 365.25
        # one-sided 5% test of H0: mean R = 0 vs positive:
        # reject if mean > 1.645 sd/sqrt(n)
        crit = 1.645 * sd / math.sqrt(n)
        # probability of observing mean <= 0 if true mean is mu
        z = mu / (sd / math.sqrt(n))
        p_neg = 0.5 * math.erfc(z / math.sqrt(2))
        # refute rule: observed mean below the lower 5% bound of the
        # backtest expectation
        lower = mu - 1.645 * sd / math.sqrt(n)
        # trades needed for the backtest mean to be distinguishable from 0
        # at 5% one-sided, 80% power
        n_needed = ((1.645 + 0.8416) * sd / mu) ** 2 if mu > 0 else None
        out[f"d{days}"] = {
            "expected_trades": n,
            "sd_of_mean_R": sd / math.sqrt(n),
            "confirm_if_mean_R_above": crit,
            "prob_mean_R_below_zero_if_backtest_true": p_neg,
            "refute_if_mean_R_below": lower,
            "trades_needed_to_confirm_backtest_mean_vs_zero": n_needed,
            "days_needed_at_demo_pace": (n_needed / taken_per_year * 365.25)
            if n_needed
            else None,
        }
    return out


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--trades", default=str(Path(__file__).resolve().parent / "inputs"))
    ap.add_argument("--out", default=str(Path(__file__).resolve().parent / "results"))
    ap.add_argument("--paths", type=int, default=10000)
    ap.add_argument("--workers", type=int, default=8)
    a = ap.parse_args()
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    df, meta = mc.load_trades(Path(a.trades))
    (out / "input_summary.json").write_text(json.dumps(meta, indent=1) + "\n")

    runs = [
        ("base", "block", 0.01),
        ("base", "iid", 0.01),
        ("haircut50", "block", 0.01),
        ("noedge", "block", 0.01),
        ("btc_stress", "block", 0.01),
        ("base", "block", 0.005),
        ("base", "block", 0.015),
        ("haircut50", "block", 0.005),
        ("haircut50", "block", 0.015),
    ]
    summary = {
        "start_equity": mc.START_EQUITY,
        "paths": a.paths,
        "mean_block_days": mc.MEAN_BLOCK_DAYS,
        "scenarios": {},
    }
    stored = {}
    for scen, meth, rp in runs:
        t = time.time()
        res = mc.run_scenario(
            scen,
            meth,
            a.paths,
            rp,
            a.trades,
            workers=a.workers,
            seed0=int(rp * 100000)
            + (0 if meth == "block" else 500)
            + {"base": 0, "haircut50": 100, "noedge": 200, "btc_stress": 300}[scen],
        )
        key = f"{scen}|{meth}|risk{rp}"
        summary["scenarios"][key] = mc.summarize(res)
        stored[key] = res
        summary["scenarios"][key]["equity_fan_monthly"] = mc.fan(res)
        print(key, f"{time.time() - t:.1f}s", flush=True)

    # 12-month return histograms for charts
    hist = {}
    for key, res in stored.items():
        ret = np.array([r["snaps"][12] / mc.START_EQUITY - 1 for r in res]) * 100
        edges = np.arange(-80, 405, 10)
        h, _ = np.histogram(np.clip(ret, -79.9, 404.9), bins=edges)
        hist[key] = {
            "bin_left_pct": edges[:-1].tolist(),
            "counts": h.tolist(),
            "share_above_400pct": float((ret >= 400).mean()),
        }
        dd = np.array([r["maxdd"] for r in res]) * 100
        e2 = np.arange(0, 85, 2.5)
        h2, _ = np.histogram(np.clip(dd, 0, 84.9), bins=e2)
        hist[key]["maxdd_bin_left_pct"] = e2[:-1].tolist()
        hist[key]["maxdd_counts"] = h2.tolist()
    (out / "histograms.json").write_text(json.dumps(hist, indent=1) + "\n")

    summary["thresholds"] = thresholds(
        df, summary["scenarios"]["base|block|risk0.01"]["mean_trades_taken_12m"]
    )
    summary["thresholds"]["mean_R_of_taken_trades_base"] = summary["scenarios"][
        "base|block|risk0.01"
    ]["mean_R_taken"]

    # historical replay through the same engine, full window and per year
    idx = np.arange(len(df))
    e = df.entry_d.to_numpy()
    x = df.exit_d.to_numpy()
    tr, _b, _ee, _r = mc.build_trades(idx, e, x, df)
    rep = mc.simulate_path(tr, float(e.max()), 0.01)
    hist_rep = {
        "full_window": {
            "years": float(e.max() / 365.25),
            "final_equity": rep["final"],
            "maxdd": rep["maxdd"],
            "trades_taken": rep["n_taken"],
            "signals": len(tr),
            "halts": rep["halt_counts"],
            "skipped": rep["skipped"],
            "pnl_by_book": {mc.BOOKS[i]: float(rep["by_book"][i]) for i in range(8)},
            "taken_by_book": {
                mc.BOOKS[i]: int(rep["taken_by_book"][i]) for i in range(8)
            },
        },
        "years": [],
    }
    for y in range(5):
        seg = [t for t in tr if y * 365.25 <= t[0] < (y + 1) * 365.25]
        seg = [(t[0] - y * 365.25, t[1] - y * 365.25, *t[2:]) for t in seg]
        r = mc.simulate_path(seg, 365.25, 0.01)
        hist_rep["years"].append(
            {
                "start": str(
                    (mc.WINDOW_START + np.timedelta64(round(y * 365.25), "D")).date()
                ),
                "days": min(365.25, float(e.max()) - y * 365.25),
                "final_equity": r["final"],
                "return_pct": (r["final"] / mc.START_EQUITY - 1) * 100,
                "maxdd": r["maxdd"],
                "trades_taken": r["n_taken"],
                "halts": r["halt_counts"],
            }
        )
    summary["historical_replay"] = hist_rep
    (out / "summary.json").write_text(
        json.dumps(summary, indent=1, default=float) + "\n"
    )
    print("done")


if __name__ == "__main__":
    main()
