"""Focused M15 discovery runner (max_workers=2, incremental save per pair).

Tests the priority REOPENED M15 hypotheses (London 07-08 UTC ORB, NY 13-14 UTC ORB, Asian 00-06 UTC ORB,
Volatility Squeeze BB/NR7) plus T09 Donchian and R09 Z-score across all 7 FX majors on both Exness profiles.
Dev window: 2020-01-01 -> 2024-12-31 (5 full years with tick spread sidecars; 3 rolling WF OOS folds 2022-2024).
"""

from __future__ import annotations

import json
import sys
import time
from concurrent.futures import ProcessPoolExecutor, as_completed
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))

from apexbt.engine import BacktestEngine
from data_loader import (
    BARS_PER_YEAR,
    MAJORS,
    compute_regime_breakdown,
    compute_rolling_dd,
    load_carry_series,
    load_exness_profiles,
    load_symbol_df,
    make_backtest_config,
    summarize_skips,
)
from runner_dev import _run_benchmarks, _run_wf_for_specs, _slice_result_metrics
from strategies import StrategySpec

OUT_DIR = Path(__file__).resolve().parents[0]
M15_START = "2020-01-01"
DEV_END = "2025-01-01"


def get_m15_focused_specs() -> list[StrategySpec]:
    return [
        # Gate 3 baselines on M15
        StrategySpec(
            "T09_n20_fixed_2.5R",
            "T09_DONCHIAN",
            False,
            "M15",
            "intraday",
            {"entry_n": 20, "exit_mode": "fixed_2.5R"},
        ),
        StrategySpec(
            "R09_z2.5_fixed_2.5R",
            "R09_ZSCORE",
            False,
            "M15",
            "intraday",
            {"window": 20, "z_entry": 2.5, "exit_mode": "fixed_2.5R"},
        ),
        # REOPENED London 07:00-08:00 UTC ORB
        StrategySpec(
            "ORBLON_7_8_fixed_2.5R",
            "ORB_LONDON",
            True,
            "M15",
            "intraday",
            {
                "range_start_h": 7,
                "range_end_h": 8,
                "entry_end_h": 12,
                "flat_h": 17,
                "exit_mode": "fixed_2.5R",
            },
        ),
        StrategySpec(
            "ORBLON_7_8_time_stop",
            "ORB_LONDON",
            True,
            "M15",
            "intraday",
            {
                "range_start_h": 7,
                "range_end_h": 8,
                "entry_end_h": 12,
                "flat_h": 17,
                "exit_mode": "time_stop",
            },
        ),
        StrategySpec(
            "ORBLON_7_8_atr_trail",
            "ORB_LONDON",
            True,
            "M15",
            "intraday",
            {
                "range_start_h": 7,
                "range_end_h": 8,
                "entry_end_h": 12,
                "flat_h": 17,
                "exit_mode": "atr_trail",
            },
        ),
        StrategySpec(
            "ORBLON_6_7_fixed_2.5R",
            "ORB_LONDON",
            True,
            "M15",
            "intraday",
            {
                "range_start_h": 6,
                "range_end_h": 7,
                "entry_end_h": 12,
                "flat_h": 17,
                "exit_mode": "fixed_2.5R",
            },
        ),
        # REOPENED NY Open ORB
        StrategySpec(
            "ORBNY_13_14_fixed_2.5R",
            "ORB_NY",
            True,
            "M15",
            "intraday",
            {
                "range_start_h": 13,
                "range_end_h": 14,
                "entry_end_h": 17,
                "flat_h": 20,
                "exit_mode": "fixed_2.5R",
            },
        ),
        StrategySpec(
            "ORBNY_13_14_time_stop",
            "ORB_NY",
            True,
            "M15",
            "intraday",
            {
                "range_start_h": 13,
                "range_end_h": 14,
                "entry_end_h": 17,
                "flat_h": 20,
                "exit_mode": "time_stop",
            },
        ),
        # REOPENED Asian Range Breakout
        StrategySpec(
            "ORBASIA_0_6_fixed_2.5R",
            "ORB_ASIAN",
            True,
            "M15",
            "intraday",
            {
                "range_start_h": 0,
                "range_end_h": 6,
                "entry_end_h": 11,
                "flat_h": 17,
                "exit_mode": "fixed_2.5R",
            },
        ),
        StrategySpec(
            "ORBASIA_0_6_time_stop",
            "ORB_ASIAN",
            True,
            "M15",
            "intraday",
            {
                "range_start_h": 0,
                "range_end_h": 6,
                "entry_end_h": 11,
                "flat_h": 17,
                "exit_mode": "time_stop",
            },
        ),
        # REOPENED Volatility Squeeze / NR7
        StrategySpec(
            "VSQ_bb_squeeze_fixed_2.5R",
            "VOL_SQUEEZE",
            True,
            "M15",
            "intraday",
            {"trigger": "bb_squeeze", "exit_mode": "fixed_2.5R"},
        ),
        StrategySpec(
            "VSQ_bb_squeeze_atr_trail",
            "VOL_SQUEEZE",
            True,
            "M15",
            "intraday",
            {"trigger": "bb_squeeze", "exit_mode": "atr_trail"},
        ),
        StrategySpec(
            "VSQ_nr7_breakout_fixed_2.5R",
            "VOL_SQUEEZE",
            True,
            "M15",
            "intraday",
            {"trigger": "nr7_breakout", "exit_mode": "fixed_2.5R"},
        ),
    ]


def process_m15(symbol: str) -> dict[str, Any]:
    out_json = OUT_DIR / "results" / f"{symbol}_M15_dev.json"
    out_trials = OUT_DIR / "results" / f"{symbol}_M15_trials.jsonl"
    if out_json.exists() and out_trials.exists():
        n_tr = sum(1 for _ in out_trials.open("r", encoding="utf-8"))
        return {"symbol": symbol, "n_trials": n_tr, "elapsed_s": 0.0}

    t0 = time.perf_counter()
    profiles = load_exness_profiles()
    carry_series = load_carry_series()
    trial_records: list[dict[str, Any]] = []
    tf = "M15"
    bpy = BARS_PER_YEAR[tf]
    df = load_symbol_df(symbol, tf, M15_START, DEV_END)
    specs = get_m15_focused_specs()
    spec_by_id = {sp.spec_id: sp for sp in specs}

    tf_block: dict[str, Any] = {
        "symbol": symbol,
        "timeframe": tf,
        "n_bars_dev": len(df),
        "dev_start": M15_START,
        "dev_end": DEV_END,
        "generated_utc": datetime.now(UTC).isoformat(timespec="seconds"),
        "profiles": {},
    }

    for pid in ("exness-standard-cent", "exness-standard"):
        prof = profiles[pid]
        cfg = make_backtest_config(symbol, tf, spread_stress_mult=1.0)
        eng = BacktestEngine(prof, cfg)

        dev_runs: list[dict[str, Any]] = []
        for sp in specs:
            res = eng.run({symbol: df}, sp.build(carry_series))
            m = res.metrics
            rdd = compute_rolling_dd(res.equity_curve)
            sk = summarize_skips(res)
            rec = {
                "stage": "dev_screen",
                "symbol": symbol,
                "timeframe": tf,
                "profile_id": pid,
                "spec_id": sp.spec_id,
                "family": sp.family,
                "reopened": sp.reopened,
                "sharpe": round(float(m.get("sharpe", 0.0)), 4),
                "sharpe_per_bar": round(float(m.get("sharpe_per_bar", 0.0)), 6),
                "n_obs": int(m.get("n_bars", 0)),
                "skewness": round(float(m.get("skewness", 0.0)), 4),
                "excess_kurtosis": round(float(m.get("excess_kurtosis", 0.0)), 4),
                "total_return": round(float(m.get("total_return", 0.0)), 4),
                "max_drawdown": round(float(m.get("max_drawdown", 0.0)), 4),
                "max_rolling_5d_dd": round(float(rdd["max_rolling_5d_dd"]), 4),
                "max_rolling_20d_dd": round(float(rdd["max_rolling_20d_dd"]), 4),
                "trade_count": int(m.get("trade_count", 0)),
                "win_rate": round(float(m.get("win_rate", 0.0)), 4),
                "profit_factor": round(float(m.get("profit_factor", 0.0)), 4),
                "skips": sk,
            }
            dev_runs.append(rec)
            trial_records.append(rec)

        tradable = [r for r in dev_runs if r["trade_count"] >= 10]
        tradable.sort(key=lambda r: r["sharpe"], reverse=True)
        wf_candidates: list[StrategySpec] = []
        seen_fam: set[str] = set()
        for r in tradable:
            if r["family"] not in seen_fam:
                wf_candidates.append(spec_by_id[r["spec_id"]])
                seen_fam.add(r["family"])
            if len(wf_candidates) >= 3:
                break
        if not wf_candidates:
            wf_candidates = specs[:2]

        wf_res = _run_wf_for_specs(
            symbol, tf, pid, prof, df, wf_candidates, carry_series, trial_records
        )

        oos_start_str = wf_res.get("oos_start", M15_START)
        oos_eval_ts = pd.Timestamp(oos_start_str, tz="UTC")
        idx_oos = int(df["ts"].searchsorted(oos_eval_ts))
        df_oos_full = df.iloc[max(0, idx_oos - 300) :].reset_index(drop=True)

        top_candidates_oos: list[dict[str, Any]] = []
        for sp in wf_candidates[:2]:
            cost_stress: dict[str, Any] = {}
            regime_1x: dict[str, Any] = {}
            m_1x: dict[str, Any] = {}
            for mult in (1.0, 1.5, 2.0):
                cfg_m = make_backtest_config(symbol, tf, spread_stress_mult=mult)
                eng_m = BacktestEngine(prof, cfg_m)
                r_m = eng_m.run({symbol: df_oos_full}, sp.build(carry_series))
                mm = _slice_result_metrics(r_m, oos_eval_ts, bpy)
                cost_stress[f"{mult:.1f}x"] = {
                    "sharpe": round(mm["sharpe"], 4),
                    "total_return": round(mm["total_return"], 4),
                    "max_drawdown": round(mm["max_drawdown"], 4),
                    "max_rolling_5d_dd": round(mm["max_rolling_5d_dd"], 4),
                    "max_rolling_20d_dd": round(mm["max_rolling_20d_dd"], 4),
                    "trade_count": mm["trade_count"],
                    "win_rate": round(mm["win_rate"], 4),
                    "profit_factor": round(mm["profit_factor"], 4),
                    "skips": mm["skips"],
                }
                trial_records.append(
                    {
                        "stage": f"oos_cost_{mult:.1f}x",
                        "symbol": symbol,
                        "timeframe": tf,
                        "profile_id": pid,
                        "spec_id": sp.spec_id,
                        "family": sp.family,
                        "reopened": sp.reopened,
                        "sharpe": mm["sharpe"],
                        "sharpe_per_bar": mm["sharpe_per_bar"],
                        "n_obs": mm["n_bars"],
                        "skewness": mm["skewness"],
                        "excess_kurtosis": mm["excess_kurtosis"],
                        "total_return": mm["total_return"],
                        "max_drawdown": mm["max_drawdown"],
                        "trade_count": mm["trade_count"],
                    }
                )
                if mult == 1.0:
                    m_1x = mm
                    regime_1x = compute_regime_breakdown(df_oos_full, r_m, bpy)

            siblings = [
                {
                    "spec_id": r["spec_id"],
                    "dev_sharpe": r["sharpe"],
                    "dev_trades": r["trade_count"],
                }
                for r in dev_runs
                if r["family"] == sp.family
            ]
            top_candidates_oos.append(
                {
                    "spec_id": sp.spec_id,
                    "family": sp.family,
                    "reopened": sp.reopened,
                    "params": sp.params,
                    "oos_span": f"{oos_start_str} -> 2024-12-31",
                    "oos_1x": cost_stress["1.0x"],
                    "oos_1x_stats": {
                        "sharpe_per_bar": round(m_1x.get("sharpe_per_bar", 0.0), 6),
                        "n_obs": m_1x.get("n_bars", 0),
                        "skewness": round(m_1x.get("skewness", 0.0), 4),
                        "excess_kurtosis": round(m_1x.get("excess_kurtosis", 0.0), 4),
                    },
                    "cost_stress": cost_stress,
                    "regime_breakdown": regime_1x,
                    "family_param_sensitivity": siblings,
                }
            )

        benches = _run_benchmarks(symbol, tf, pid, prof, df, oos_start_str)
        fam_best: dict[str, dict[str, Any]] = {}
        for r in dev_runs:
            f = r["family"]
            if f not in fam_best or r["sharpe"] > fam_best[f]["sharpe"]:
                fam_best[f] = r

        tf_block["profiles"][pid] = {
            "dev_family_best": fam_best,
            "wf_selection_oos": wf_res,
            "top_candidates_oos": top_candidates_oos,
            "benchmarks_oos": benches,
        }

    out_json.write_text(json.dumps(tf_block, indent=2), encoding="utf-8")
    with out_trials.open("w", encoding="utf-8") as fh:
        for tr in trial_records:
            fh.write(json.dumps(tr) + "\n")
    elapsed = round(time.perf_counter() - t0, 1)
    print(
        f"[{symbol} M15] SAVED in {elapsed}s | trials={len(trial_records)}", flush=True
    )
    return {"symbol": symbol, "n_trials": len(trial_records), "elapsed_s": elapsed}


def main() -> None:
    t0 = time.perf_counter()
    print("Starting M15 focused runner (max_workers=2)...", flush=True)
    with ProcessPoolExecutor(max_workers=2) as ex:
        futs = {ex.submit(process_m15, sym): sym for sym in MAJORS}
        for fut in as_completed(futs):
            fut.result()
    print(f"ALL 7 M15 DONE in {time.perf_counter() - t0:.1f}s", flush=True)


if __name__ == "__main__":
    main()
