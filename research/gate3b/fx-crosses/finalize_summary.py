"""Recompute apples-to-apples annualized DSR across all saved FX cross results,
update per-instrument JSONs and results/summary.json, and print full report tables.
"""

import json
import math
from pathlib import Path
import numpy as np
from apexbt import deflated_sharpe_ratio

OUT_DIR = Path(__file__).resolve().parent
CROSSES = [
    "EURGBP",
    "GBPJPY",
    "EURJPY",
    "AUDJPY",
    "AUDCAD",
    "GBPCHF",
    "CHFJPY",
    "NZDJPY",
]
BARS_PER_YEAR = {
    "D1": 252.0,
    "H4": 252.0 * 6.0,
    "H1": 252.0 * 24.0,
    "M15": 252.0 * 96.0,
}

all_trials = []
for sym in CROSSES:
    p = OUT_DIR / "results" / f"trials_{sym}.jsonl"
    if p.exists():
        for line in p.read_text(encoding="utf-8").splitlines():
            if line.strip():
                all_trials.append(json.loads(line))

with (OUT_DIR / "trials_ledger.jsonl").open("w", encoding="utf-8") as fh:
    for rec in all_trials:
        fh.write(json.dumps(rec) + "\n")

n_total = len(all_trials)
sr_ann_all = [
    float(r["sharpe_annual"])
    for r in all_trials
    if math.isfinite(float(r["sharpe_annual"]))
]
sr_ann_var = float(np.var(sr_ann_all, ddof=1)) if len(sr_ann_all) > 1 else 0.05

summary_rows = []
for sym in CROSSES:
    ip = OUT_DIR / "results" / f"{sym}.json"
    if not ip.exists():
        continue
    r = json.loads(ip.read_text(encoding="utf-8"))
    for pid, pdata in r["profiles"].items():
        pdata["horizons"] = {}
        for horizon, tfs in [("swing", ["D1", "H4"]), ("intraday", ["H1", "M15"])]:
            avail = [tf for tf in tfs if tf in pdata["timeframes"]]
            if not avail:
                continue
            best_tf = max(
                avail,
                key=lambda tf: (
                    1
                    if pdata["timeframes"][tf]["best_fixed_config"]["oos_metrics"][
                        "trade_count"
                    ]
                    >= 15
                    else 0,
                    pdata["timeframes"][tf]["best_fixed_config"]["oos_metrics"][
                        "sharpe"
                    ],
                ),
            )
            tf_data = pdata["timeframes"][best_tf]
            bfc = tf_data["best_fixed_config"]
            m = bfc["oos_metrics"]
            bpy = BARS_PER_YEAR[best_tf]
            dsr_res = deflated_sharpe_ratio(
                observed_sr=m["sharpe"],
                n_trials=max(n_total, 1),
                n_obs=max(m["n_bars"], 3),
                skew=m["skewness"],
                excess_kurtosis=m["excess_kurtosis"],
                sr_var=max(sr_ann_var, 1e-6),
                annualized=True,
                bars_per_year=bpy,
            )
            dsr_val = float(dsr_res.dsr)
            exp_max_sr = float(dsr_res.expected_max_sr)

            cs15 = tf_data["cost_sensitivity_oos"].get("1.5x", {}).get("sharpe")
            cs20 = tf_data["cost_sensitivity_oos"].get("2.0x", {}).get("sharpe")
            cs25 = tf_data["cost_sensitivity_oos"].get("2.5x", {}).get("sharpe")
            ho = tf_data.get("holdout", {})
            ho_m10 = (
                ho.get("metrics_by_cost", {}).get("1.0x", {})
                if ho.get("evaluated")
                else {}
            )
            ho_m15 = (
                ho.get("metrics_by_cost", {}).get("1.5x", {})
                if ho.get("evaluated")
                else {}
            )
            ho_m20 = (
                ho.get("metrics_by_cost", {}).get("2.0x", {})
                if ho.get("evaluated")
                else {}
            )
            ho_m25 = (
                ho.get("metrics_by_cost", {}).get("2.5x", {})
                if ho.get("evaluated")
                else {}
            )
            ho_sr = ho_m10.get("sharpe")

            t03_sr = (
                tf_data["benchmarks_oos"].get("T03_HIST_MEAN", {}).get("sharpe", 0.0)
            )
            t01_sr = tf_data["benchmarks_oos"].get("T01_BASE", {}).get("sharpe", 0.0)
            bh_sr = tf_data["benchmarks_oos"].get("BUY_AND_HOLD", {}).get("sharpe", 0.0)

            # Disciplined verdict criteria
            if (
                m["sharpe"] >= 0.35
                and m["trade_count"] >= 30
                and m["sharpe"] > max(0.0, t03_sr, bh_sr)
                and (cs20 is not None and cs20 > 0.0)
                and (dsr_val >= 0.50 or (ho_sr is not None and ho_sr > 0.0))
            ):
                verdict = "ADMIT-CANDIDATE"
            elif m["sharpe"] >= 0.15 and m["trade_count"] >= 20 and m["sharpe"] > 0.0:
                verdict = "WATCHLIST"
            else:
                verdict = "NO TRADE"

            h_obj = {
                "best_timeframe": best_tf,
                "best_config": bfc["id"],
                "family": bfc["family"],
                "reopened": bfc["reopened"],
                "oos_sharpe": m["sharpe"],
                "oos_return": m["total_return"],
                "oos_cagr": m["cagr"],
                "oos_max_dd": m["max_drawdown"],
                "oos_r5d_dd": m["rolling_5d_dd"],
                "oos_r20d_dd": m["rolling_20d_dd"],
                "oos_trades": m["trade_count"],
                "oos_win_rate": m["win_rate"],
                "oos_pf": m["profit_factor"],
                "oos_skips": m["skip_counts"],
                "oos_sr_1p5x": cs15,
                "oos_sr_2p0x": cs20,
                "oos_sr_2p5x": cs25,
                "bench_t03_sr": t03_sr,
                "bench_t01_sr": t01_sr,
                "bench_bh_sr": bh_sr,
                "dsr_full_N": round(dsr_val, 4),
                "expected_max_sr": round(exp_max_sr, 4),
                "holdout_evaluated": bool(ho.get("evaluated")),
                "holdout_contamination": ho.get("contamination_label"),
                "holdout_sharpe_1p0x": ho_sr,
                "holdout_return_1p0x": ho_m10.get("total_return"),
                "holdout_max_dd_1p0x": ho_m10.get("max_drawdown"),
                "holdout_r5d_dd_1p0x": ho_m10.get("rolling_5d_dd"),
                "holdout_r20d_dd_1p0x": ho_m10.get("rolling_20d_dd"),
                "holdout_trades_1p0x": ho_m10.get("trade_count"),
                "holdout_sharpe_1p5x": ho_m15.get("sharpe"),
                "holdout_sharpe_2p0x": ho_m20.get("sharpe"),
                "holdout_sharpe_2p5x": ho_m25.get("sharpe"),
                "verdict": verdict,
            }
            pdata["horizons"][horizon] = h_obj
            summary_rows.append(
                {"symbol": sym, "profile": pid, "horizon": horizon, **h_obj}
            )

    ip.write_text(json.dumps(r, indent=2), encoding="utf-8")

summary = {
    "total_trials": n_total,
    "sharpe_annual_variance": round(sr_ann_var, 6),
    "rows": summary_rows,
}
(OUT_DIR / "results" / "summary.json").write_text(
    json.dumps(summary, indent=2), encoding="utf-8"
)
print(
    f"Finalized summary.json: N={n_total} trials | annual SR var={sr_ann_var:.4f} | rows={len(summary_rows)}"
)
for row in summary_rows:
    p_short = "CENT" if "cent" in row["profile"] else "STD "
    ho_s = (
        f"{row['holdout_sharpe_1p0x']:+.2f}"
        if row["holdout_sharpe_1p0x"] is not None
        else "  N/A"
    )
    c20 = f"{row['oos_sr_2p0x']:+.2f}" if row["oos_sr_2p0x"] is not None else " N/A"
    c25 = f"{row['oos_sr_2p5x']:+.2f}" if row["oos_sr_2p5x"] is not None else " N/A"
    print(
        f"{row['symbol']} {p_short} {row['horizon']:8s} | {row['best_timeframe']:3s} {row['best_config']:23s} | OOS={row['oos_sharpe']:+.2f} tr={row['oos_trades']:4d} 2x={c20} 2.5x={c25} | DSR={row['dsr_full_N']:.3f} | HO={ho_s} | {row['verdict']}"
    )
