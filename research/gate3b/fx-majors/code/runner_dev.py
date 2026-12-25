"""Stage 1-3 Development, Rolling Walk-Forward OOS, Benchmarks, Cost/Param Sensitivity & Regime Analysis.

Runs strictly on development data (<= 2024-12-31). NEVER touches the 2025-01-01+ locked holdout.
Parallelized across the 7 FX majors using ProcessPoolExecutor(max_workers=7).
"""

from __future__ import annotations

import json
import math
import os
import sys
import time
from concurrent.futures import ProcessPoolExecutor, as_completed
from dataclasses import asdict
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))

from apexbt.benchmarks import (
    BuyAndHoldStrategy,
    FlatCashStrategy,
    T03HistoricalMeanStrategy,
)
from apexbt.engine import BacktestEngine
from apexbt.metrics import compute_metrics, equity_returns
from apexbt.strategy import T01TSMOMStrategy
from apexbt.validation import TrialsLedger, deflated_sharpe_ratio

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
from strategies import StrategySpec, get_predeclared_specs

OUT_DIR = Path(__file__).resolve().parents[0]
DEV_END = "2025-01-01"

DEV_START: dict[str, str] = {
    "D1": "2009-01-01",
    "H4": "2015-01-01",
    "H1": "2015-01-01",
    "M15": "2019-01-01",
}

# Rolling walk-forward fold schedules (bars)
WF_PARAMS: dict[str, dict[str, int]] = {
    "D1": {"is_bars": 1008, "oos_bars": 252, "step_bars": 252, "warmup": 260},
    "H4": {"is_bars": 3120, "oos_bars": 1560, "step_bars": 1560, "warmup": 260},
    "H1": {"is_bars": 12000, "oos_bars": 6000, "step_bars": 6000, "warmup": 260},
    "M15": {"is_bars": 48000, "oos_bars": 24000, "step_bars": 24000, "warmup": 300},
}


def _slice_result_metrics(
    res: Any, eval_start_ts: pd.Timestamp, bars_per_year: float
) -> dict[str, Any]:
    """Compute metrics strictly on bars >= eval_start_ts (after warmup)."""
    eq_sub = [p for p in res.equity_curve if pd.Timestamp(p.ts) >= eval_start_ts]
    tr_sub = [t for t in res.trades if pd.Timestamp(t.entry_ts) >= eval_start_ts]
    sk_sub = [s for s in res.skipped if pd.Timestamp(s.ts) >= eval_start_ts]
    if len(eq_sub) < 5:
        return {
            "sharpe": 0.0,
            "sharpe_per_bar": 0.0,
            "total_return": 0.0,
            "max_drawdown": 0.0,
            "trade_count": len(tr_sub),
            "win_rate": 0.0,
            "profit_factor": 0.0,
            "n_bars": len(eq_sub),
            "skewness": 0.0,
            "excess_kurtosis": 0.0,
            "max_rolling_5d_dd": 0.0,
            "max_rolling_20d_dd": 0.0,
            "skips": {},
        }
    m = compute_metrics(
        equity_curve=eq_sub,
        trades=tr_sub,
        skipped=sk_sub,
        initial_equity=eq_sub[0].equity_usd,
        bars_per_year=bars_per_year,
    )
    rdd = compute_rolling_dd(eq_sub)
    sk_counts: dict[str, int] = {}
    for s in sk_sub:
        k = str(s.reason.value)
        sk_counts[k] = sk_counts.get(k, 0) + 1
    return {
        "sharpe": float(m.get("sharpe", 0.0)),
        "sharpe_per_bar": float(m.get("sharpe_per_bar", 0.0)),
        "total_return": float(m.get("total_return", 0.0)),
        "max_drawdown": float(m.get("max_drawdown", 0.0)),
        "trade_count": int(m.get("trade_count", 0)),
        "win_rate": float(m.get("win_rate", 0.0)),
        "profit_factor": float(m.get("profit_factor", 0.0)),
        "n_bars": int(m.get("n_bars", len(eq_sub))),
        "skewness": float(m.get("skewness", 0.0)),
        "excess_kurtosis": float(m.get("excess_kurtosis", 0.0)),
        "max_rolling_5d_dd": float(rdd["max_rolling_5d_dd"]),
        "max_rolling_20d_dd": float(rdd["max_rolling_20d_dd"]),
        "skips": sk_counts,
        "eq_returns": equity_returns(eq_sub).tolist(),
    }


def _run_wf_for_specs(
    symbol: str,
    tf: str,
    profile_id: str,
    profile: Any,
    df: pd.DataFrame,
    specs: list[StrategySpec],
    carry_series: dict[str, tuple[np.ndarray, np.ndarray]],
    trial_records: list[dict[str, Any]],
) -> dict[str, Any]:
    """True rolling walk-forward: on each fold k, select best spec on IS_k, evaluate strictly on OOS_k."""
    wfp = WF_PARAMS[tf]
    is_bars = wfp["is_bars"]
    oos_bars = wfp["oos_bars"]
    step_bars = wfp["step_bars"]
    warmup = wfp["warmup"]
    bpy = BARS_PER_YEAR[tf]
    cfg = make_backtest_config(symbol, tf, spread_stress_mult=1.0)
    eng = BacktestEngine(profile, cfg)

    n = len(df)
    folds: list[tuple[int, int, int]] = []
    start = warmup
    while start + is_bars + oos_bars <= n:
        folds.append((start, start + is_bars, start + is_bars + oos_bars))
        start += step_bars

    if not folds:
        return {
            "folds": [],
            "oos_sharpe": 0.0,
            "oos_total_return": 0.0,
            "oos_trades": 0,
        }

    oos_rets_all: list[float] = []
    oos_trades_total = 0
    oos_max_dd = 0.0
    oos_max_5d = 0.0
    oos_max_20d = 0.0
    oos_skips_agg: dict[str, int] = {}
    fold_summaries: list[dict[str, Any]] = []
    winner_counts: dict[str, int] = {}

    for f_idx, (is_s, is_e, oos_e) in enumerate(folds):
        df_is = df.iloc[max(0, is_s - warmup) : is_e].reset_index(drop=True)
        is_eval_ts = pd.Timestamp(df.iloc[is_s]["ts"])
        best_spec = specs[0]
        best_is_sr = -1e9
        best_is_trades = 0

        for sp in specs:
            r_is = eng.run({symbol: df_is}, sp.build(carry_series))
            m_is = _slice_result_metrics(r_is, is_eval_ts, bpy)
            trial_records.append(
                {
                    "stage": "wf_is",
                    "symbol": symbol,
                    "timeframe": tf,
                    "profile_id": profile_id,
                    "fold": f_idx,
                    "spec_id": sp.spec_id,
                    "family": sp.family,
                    "reopened": sp.reopened,
                    "sharpe": m_is["sharpe"],
                    "sharpe_per_bar": m_is["sharpe_per_bar"],
                    "n_obs": m_is["n_bars"],
                    "skewness": m_is["skewness"],
                    "excess_kurtosis": m_is["excess_kurtosis"],
                    "total_return": m_is["total_return"],
                    "max_drawdown": m_is["max_drawdown"],
                    "trade_count": m_is["trade_count"],
                }
            )
            # Prefer positive trades (>= 5 in IS) so flat/untraded specs don't win ties over working ones
            score = m_is["sharpe"] if m_is["trade_count"] >= 5 else -99.0
            if score > best_is_sr:
                best_is_sr = score
                best_spec = sp
                best_is_trades = m_is["trade_count"]

        # Evaluate selected IS winner strictly on OOS fold
        df_oos = df.iloc[max(0, is_e - warmup) : oos_e].reset_index(drop=True)
        oos_eval_ts = pd.Timestamp(df.iloc[is_e]["ts"])
        r_oos = eng.run({symbol: df_oos}, best_spec.build(carry_series))
        m_oos = _slice_result_metrics(r_oos, oos_eval_ts, bpy)
        trial_records.append(
            {
                "stage": "wf_oos",
                "symbol": symbol,
                "timeframe": tf,
                "profile_id": profile_id,
                "fold": f_idx,
                "spec_id": best_spec.spec_id,
                "family": best_spec.family,
                "reopened": best_spec.reopened,
                "sharpe": m_oos["sharpe"],
                "sharpe_per_bar": m_oos["sharpe_per_bar"],
                "n_obs": m_oos["n_bars"],
                "skewness": m_oos["skewness"],
                "excess_kurtosis": m_oos["excess_kurtosis"],
                "total_return": m_oos["total_return"],
                "max_drawdown": m_oos["max_drawdown"],
                "trade_count": m_oos["trade_count"],
            }
        )

        winner_counts[best_spec.spec_id] = winner_counts.get(best_spec.spec_id, 0) + 1
        oos_rets_all.extend(m_oos["eq_returns"])
        oos_trades_total += m_oos["trade_count"]
        oos_max_dd = max(oos_max_dd, m_oos["max_drawdown"])
        oos_max_5d = max(oos_max_5d, m_oos["max_rolling_5d_dd"])
        oos_max_20d = max(oos_max_20d, m_oos["max_rolling_20d_dd"])
        for k, v in m_oos["skips"].items():
            oos_skips_agg[k] = oos_skips_agg.get(k, 0) + v

        fold_summaries.append(
            {
                "fold": f_idx,
                "oos_start": str(oos_eval_ts.date()),
                "oos_end": str(pd.Timestamp(df.iloc[oos_e - 1]["ts"]).date()),
                "chosen_spec": best_spec.spec_id,
                "chosen_family": best_spec.family,
                "is_sharpe": round(best_is_sr if best_is_sr > -90 else 0.0, 4),
                "is_trades": best_is_trades,
                "oos_sharpe": round(m_oos["sharpe"], 4),
                "oos_return": round(m_oos["total_return"], 4),
                "oos_max_dd": round(m_oos["max_drawdown"], 4),
                "oos_trades": m_oos["trade_count"],
            }
        )

    arr = np.array(oos_rets_all, dtype=np.float64)
    if len(arr) > 10 and np.std(arr, ddof=1) > 1e-12:
        sr_bar = float(np.mean(arr) / np.std(arr, ddof=1))
        sr_ann = sr_bar * math.sqrt(bpy)
        eq_stitched = np.cumprod(1.0 + arr)
        tot_ret = float(eq_stitched[-1] - 1.0)
        peaks = np.maximum.accumulate(eq_stitched)
        stitched_dd = float(np.max((peaks - eq_stitched) / peaks))
        skew = float(pd.Series(arr).skew()) if len(arr) > 3 else 0.0
        kurt = float(pd.Series(arr).kurt()) if len(arr) > 3 else 0.0
    else:
        sr_bar = sr_ann = tot_ret = stitched_dd = skew = kurt = 0.0

    # Most frequently chosen spec in WF
    modal_spec = (
        max(winner_counts.items(), key=lambda kv: kv[1])[0] if winner_counts else ""
    )

    return {
        "n_folds": len(folds),
        "oos_start": fold_summaries[0]["oos_start"],
        "oos_end": fold_summaries[-1]["oos_end"],
        "oos_sharpe": round(sr_ann, 4),
        "oos_sharpe_per_bar": round(sr_bar, 6),
        "oos_total_return": round(tot_ret, 4),
        "oos_max_dd": round(max(oos_max_dd, stitched_dd), 4),
        "oos_max_5d_dd": round(oos_max_5d, 4),
        "oos_max_20d_dd": round(oos_max_20d, 4),
        "oos_trades": oos_trades_total,
        "oos_n_obs": len(arr),
        "oos_skewness": round(skew, 4),
        "oos_excess_kurtosis": round(kurt, 4),
        "oos_skips": oos_skips_agg,
        "modal_spec": modal_spec,
        "winner_counts": winner_counts,
        "folds": fold_summaries,
    }


def _run_benchmarks(
    symbol: str,
    tf: str,
    profile_id: str,
    profile: Any,
    df: pd.DataFrame,
    oos_start_str: str,
) -> dict[str, Any]:
    """Run T03, T01 default, BuyAndHold (unstopped), and FlatCash on the OOS date range."""
    cfg = make_backtest_config(symbol, tf, spread_stress_mult=1.0)
    eng = BacktestEngine(profile, cfg)
    bpy = BARS_PER_YEAR[tf]
    eval_ts = pd.Timestamp(oos_start_str, tz="UTC")
    # Prepend 300 bars of warmup before eval_ts
    idx_start = int(df["ts"].searchsorted(eval_ts))
    df_sub = df.iloc[max(0, idx_start - 300) :].reset_index(drop=True)

    benches = {
        "T03_HistoricalMean": T03HistoricalMeanStrategy(),
        "T01_Default": T01TSMOMStrategy(
            lookback_bars=60 if tf != "D1" else 252, rebalance_every_bars=21
        ),
        "BuyAndHold_Unstopped": BuyAndHoldStrategy(),
        "FlatCash": FlatCashStrategy(),
    }
    out: dict[str, Any] = {}
    for bname, strat in benches.items():
        r = eng.run({symbol: df_sub}, strat)
        m = _slice_result_metrics(r, eval_ts, bpy)
        out[bname] = {
            "sharpe": round(m["sharpe"], 4),
            "total_return": round(m["total_return"], 4),
            "max_drawdown": round(m["max_drawdown"], 4),
            "trade_count": m["trade_count"],
        }
    return out


def process_symbol_tf(symbol: str, tf: str) -> dict[str, Any]:
    """Run Stage 1-3 for one (symbol, timeframe) and save incrementally to disk."""
    out_json = OUT_DIR / "results" / f"{symbol}_{tf}_dev.json"
    out_trials = OUT_DIR / "results" / f"{symbol}_{tf}_trials.jsonl"
    if out_json.exists() and out_trials.exists():
        n_tr = sum(1 for _ in out_trials.open("r", encoding="utf-8"))
        print(f"[{symbol} {tf}] already exists ({n_tr} trials), skipping.", flush=True)
        return {"symbol": symbol, "tf": tf, "n_trials": n_tr, "elapsed_s": 0.0}

    t0 = time.perf_counter()
    profiles = load_exness_profiles()
    carry_series = load_carry_series()
    trial_records: list[dict[str, Any]] = []

    df = load_symbol_df(symbol, tf, DEV_START[tf], DEV_END)
    specs = get_predeclared_specs(tf)
    bpy = BARS_PER_YEAR[tf]
    tf_block: dict[str, Any] = {
        "symbol": symbol,
        "timeframe": tf,
        "n_bars_dev": len(df),
        "dev_start": DEV_START[tf],
        "dev_end": DEV_END,
        "generated_utc": datetime.now(UTC).isoformat(timespec="seconds"),
        "profiles": {},
    }

    for pid in ("exness-standard-cent", "exness-standard"):
        prof = profiles[pid]
        cfg = make_backtest_config(symbol, tf, spread_stress_mult=1.0)
        eng = BacktestEngine(prof, cfg)

        dev_runs: list[dict[str, Any]] = []
        spec_by_id = {sp.spec_id: sp for sp in specs}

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
            if len(wf_candidates) >= (4 if tf == "M15" else 6):
                break
        if not wf_candidates:
            wf_candidates = specs[:2]

        wf_res = _run_wf_for_specs(
            symbol, tf, pid, prof, df, wf_candidates, carry_series, trial_records
        )

        oos_start_str = wf_res.get("oos_start", DEV_START[tf])
        oos_eval_ts = pd.Timestamp(oos_start_str, tz="UTC")
        idx_oos = int(df["ts"].searchsorted(oos_eval_ts))
        df_oos_full = df.iloc[max(0, idx_oos - 300) :].reset_index(drop=True)

        top_candidates_oos: list[dict[str, Any]] = []
        for sp in wf_candidates[:3]:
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

    # Incremental write immediately after this (symbol, tf) finishes
    out_json.write_text(json.dumps(tf_block, indent=2), encoding="utf-8")
    with out_trials.open("w", encoding="utf-8") as fh:
        for tr in trial_records:
            fh.write(json.dumps(tr) + "\n")

    elapsed = round(time.perf_counter() - t0, 1)
    print(
        f"[{symbol} {tf}] SAVED in {elapsed}s | trials={len(trial_records)}", flush=True
    )
    return {
        "symbol": symbol,
        "tf": tf,
        "n_trials": len(trial_records),
        "elapsed_s": elapsed,
    }


def main() -> None:
    t0 = time.perf_counter()
    # Prioritise D1 -> H4 -> H1 -> M15 with max_workers=2
    tfs = sys.argv[1:] if len(sys.argv) > 1 else ["D1", "H4", "H1", "M15"]
    print(
        f"Starting Gate 3B FX Majors incremental runner (max_workers=2) for TFs={tfs}...",
        flush=True,
    )
    for tf in tfs:
        print(
            f"=== Starting timeframe {tf} across {len(MAJORS)} pairs (2 workers) ===",
            flush=True,
        )
        with ProcessPoolExecutor(max_workers=2) as ex:
            futs = {ex.submit(process_symbol_tf, sym, tf): sym for sym in MAJORS}
            for fut in as_completed(futs):
                sym = futs[fut]
                res = fut.result()
        print(
            f"=== Completed timeframe {tf} ({round(time.perf_counter() - t0, 1)}s elapsed) ===",
            flush=True,
        )

    # Merge all available per-(symbol, tf) files into per-symbol dev JSON and master trials ledger
    master_ledger = OUT_DIR / "trials_ledger.jsonl"
    total_trials = 0
    with master_ledger.open("w", encoding="utf-8") as out_fh:
        for sym in MAJORS:
            sym_doc: dict[str, Any] = {
                "symbol": sym,
                "generated_utc": datetime.now(UTC).isoformat(timespec="seconds"),
                "timeframes": {},
            }
            for tf in ("D1", "H4", "H1", "M15"):
                jf = OUT_DIR / "results" / f"{sym}_{tf}_dev.json"
                tf_f = OUT_DIR / "results" / f"{sym}_{tf}_trials.jsonl"
                if jf.exists():
                    sym_doc["timeframes"][tf] = json.loads(
                        jf.read_text(encoding="utf-8")
                    )
                if tf_f.exists():
                    for line in tf_f.read_text(encoding="utf-8").splitlines():
                        if line.strip():
                            out_fh.write(line + "\n")
                            total_trials += 1
            (OUT_DIR / "results" / f"{sym}_dev.json").write_text(
                json.dumps(sym_doc, indent=2), encoding="utf-8"
            )

    print(
        f"INCREMENTAL RUN COMPLETE in {time.perf_counter() - t0:.1f}s | total_trials={total_trials}",
        flush=True,
    )


if __name__ == "__main__":
    main()
