"""Main Gate 3B Metals walk-forward discovery runner (XAUUSD & XAGUSD).

Runs all pre-declared strategy families, benchmarks, GSR cross-metal filters,
cost sensitivity (1.0x/1.5x/2.0x), causal regime breakdown, rolling 5d/20d DD,
and logs every trial to trials_ledger.jsonl.
"""

from __future__ import annotations

import argparse
import json
import math
import time
from concurrent.futures import ProcessPoolExecutor, as_completed
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

from apexbt import (
    BuyAndHoldStrategy,
    T01TSMOMStrategy,
    T03HistoricalMeanStrategy,
    TrialsLedger,
    deflated_sharpe_ratio,
    equity_returns,
)
from common import (
    BARS_PER_YEAR,
    HOLDOUT_START_TS,
    OUT_DIR,
    RESULTS_DIR,
    WF_CONFIGS,
    build_engine,
    causal_regime_breakdown,
    holdout_label,
    load_metals_data,
    load_profiles,
    run_warmup_window,
    stitch_oos_results,
)
from strategies import (
    GSRFilteredStrategy,
    MA01EMACrossover,
    MT01ROCTrend,
    R09MetalsReversion,
    SB01SessionBreakout,
    T01MetalsTSMOM,
    T02MetalsMultiHorizon,
    T09MetalsDonchian,
    VS01VolSqueezeBreakout,
)


def build_grid(symbol: str, timeframe: str) -> list[dict[str, Any]]:
    """Return pre-declared list of config specs matching PLAN.md exactly."""
    specs: list[dict[str, Any]] = []

    # 1. T01 TSMOM
    t01_lbs = {
        "D1": [20, 60, 120, 252],
        "H4": [30, 120, 240],
        "H1": [24, 72, 168],
        "M15": [32, 96, 288],
    }[timeframe]
    for lb in t01_lbs:
        for ex, k in [("atr_trail", 2.0), ("fixed_25r", 1.5)]:
            specs.append(
                {
                    "family": "T01_TSMOM",
                    "reopened": False,
                    "config_id": f"T01_lb{lb}_{ex}",
                    "params": {"lookback": lb, "exit_mode": ex, "stop_atr_mult": k},
                }
            )

    # 2. T02 Multi-Horizon Trend
    t02_trips = {
        "D1": [(20, 60, 252), (10, 40, 120)],
        "H4": [(30, 120, 360), (15, 60, 180)],
        "H1": [(24, 72, 240), (12, 48, 168)],
        "M15": [(32, 96, 384), (16, 64, 256)],
    }[timeframe]
    for trip in t02_trips:
        t_lbl = "_".join(map(str, trip))
        for ex, k in [("atr_trail", 2.0), ("fixed_25r", 1.5)]:
            specs.append(
                {
                    "family": "T02_MULTI_TREND",
                    "reopened": False,
                    "config_id": f"T02_{t_lbl}_{ex}",
                    "params": {
                        "lookbacks": list(trip),
                        "exit_mode": ex,
                        "stop_atr_mult": k,
                    },
                }
            )

    # 3. T09 Donchian Breakout / Ensemble
    t09_chs = {
        "D1": [
            ("20_10", [[20, 10]]),
            ("55_20", [[55, 20]]),
            ("ens_20_55_100", [[20, 10], [55, 20], [100, 50]]),
        ],
        "H4": [
            ("20_10", [[20, 10]]),
            ("55_20", [[55, 20]]),
            ("ens_20_55_100", [[20, 10], [55, 20], [100, 50]]),
        ],
        "H1": [
            ("24_12", [[24, 12]]),
            ("72_24", [[72, 24]]),
            ("ens_24_72_144", [[24, 12], [72, 24], [144, 72]]),
        ],
        "M15": [
            ("32_16", [[32, 16]]),
            ("96_32", [[96, 32]]),
            ("ens_32_96_192", [[32, 16], [96, 32], [192, 96]]),
        ],
    }[timeframe]
    for ch_lbl, chs in t09_chs:
        for ex, k in [("channel", 2.0), ("atr_trail", 2.0), ("fixed_25r", 1.5)]:
            specs.append(
                {
                    "family": "T09_DONCHIAN",
                    "reopened": False,
                    "config_id": f"T09_{ch_lbl}_{ex}",
                    "params": {"channels": chs, "exit_mode": ex, "stop_atr_mult": k},
                }
            )

    # 4. R09 Z-score / Bollinger Reversion
    for lb in [20, 40]:
        for z in [2.0, 2.5]:
            for ex in ["fixed_25r", "time_stop"]:
                specs.append(
                    {
                        "family": "R09_REVERSION",
                        "reopened": False,
                        "config_id": f"R09_lb{lb}_z{z}_{ex}",
                        "params": {
                            "lookback": lb,
                            "z_entry": z,
                            "exit_mode": ex,
                            "stop_atr_mult": 1.5,
                            "max_hold_bars": 15,
                        },
                    }
                )

    # 5. SB01 Session Breakout [REOPENED] (H1 & M15 only)
    if timeframe in ("H1", "M15"):
        for sess in ["london_open", "ny_open"]:
            for ex, k in [("fixed_25r", 1.0), ("atr_trail", 1.5)]:
                specs.append(
                    {
                        "family": "SB01_SESSION_BO",
                        "reopened": True,
                        "config_id": f"SB01_{sess}_{ex}",
                        "params": {
                            "session": sess,
                            "exit_mode": ex,
                            "stop_atr_mult": k,
                        },
                    }
                )

    # 6. VS01 Volatility Squeeze / NR7 [REOPENED]
    for mode in ["bb_squeeze", "nr7_atr"]:
        for blen in [10, 20]:
            for ex, k in [("fixed_25r", 1.5), ("atr_trail", 2.0), ("time_stop", 1.5)]:
                specs.append(
                    {
                        "family": "VS01_VOL_SQUEEZE",
                        "reopened": True,
                        "config_id": f"VS01_{mode}_b{blen}_{ex}",
                        "params": {
                            "squeeze_mode": mode,
                            "breakout_len": blen,
                            "exit_mode": ex,
                            "stop_atr_mult": k,
                            "max_hold_bars": 15,
                        },
                    }
                )

    # 7. MA01 Moving-Average Crossover [REOPENED]
    ma_pairs = {
        "D1": [(10, 50), (20, 100), (50, 200)],
        "H4": [(12, 48), (24, 96)],
        "H1": [(12, 48), (24, 120)],
        "M15": [(16, 64), (32, 128)],
    }[timeframe]
    for f, s in ma_pairs:
        for ex, k in [("atr_trail", 2.0), ("fixed_25r", 1.5)]:
            specs.append(
                {
                    "family": "MA01_EMA_CROSS",
                    "reopened": True,
                    "config_id": f"MA01_{f}_{s}_{ex}",
                    "params": {
                        "fast_len": f,
                        "slow_len": s,
                        "exit_mode": ex,
                        "stop_atr_mult": k,
                    },
                }
            )

    # 8. MT01 Momentum (ROC) with Trend Filter [REOPENED]
    mt_pairs = {
        "D1": [(10, 100), (20, 200)],
        "H4": [(12, 120), (24, 240)],
        "H1": [(12, 120), (24, 240)],
        "M15": [(16, 160), (32, 320)],
    }[timeframe]
    for roc_l, tr_l in mt_pairs:
        for ex, k in [("fixed_25r", 1.5), ("atr_trail", 2.0), ("time_stop", 1.5)]:
            specs.append(
                {
                    "family": "MT01_ROC_TREND",
                    "reopened": True,
                    "config_id": f"MT01_r{roc_l}_t{tr_l}_{ex}",
                    "params": {
                        "roc_len": roc_l,
                        "trend_len": tr_l,
                        "exit_mode": ex,
                        "stop_atr_mult": k,
                        "max_hold_bars": 20,
                    },
                }
            )

    return specs


def instantiate_strategy(symbol: str, spec: dict[str, Any]):
    fam = spec["family"]
    p = spec["params"]
    if fam == "T01_TSMOM":
        base = T01MetalsTSMOM(symbol, p["lookback"], p["exit_mode"], p["stop_atr_mult"])
    elif fam == "T02_MULTI_TREND":
        base = T02MetalsMultiHorizon(
            symbol, tuple(p["lookbacks"]), p["exit_mode"], p["stop_atr_mult"]
        )
    elif fam == "T09_DONCHIAN":
        chs = tuple(tuple(c) for c in p["channels"])
        base = T09MetalsDonchian(symbol, chs, p["exit_mode"], p["stop_atr_mult"])
    elif fam == "R09_REVERSION":
        base = R09MetalsReversion(
            symbol,
            p["lookback"],
            p["z_entry"],
            p["exit_mode"],
            p["stop_atr_mult"],
            p["max_hold_bars"],
        )
    elif fam == "SB01_SESSION_BO":
        base = SB01SessionBreakout(
            symbol, p["session"], p["exit_mode"], p["stop_atr_mult"]
        )
    elif fam == "VS01_VOL_SQUEEZE":
        base = VS01VolSqueezeBreakout(
            symbol,
            p["squeeze_mode"],
            p["breakout_len"],
            p["exit_mode"],
            p["stop_atr_mult"],
            p["max_hold_bars"],
        )
    elif fam == "MA01_EMA_CROSS":
        base = MA01EMACrossover(
            symbol, p["fast_len"], p["slow_len"], p["exit_mode"], p["stop_atr_mult"]
        )
    elif fam == "MT01_ROC_TREND":
        base = MT01ROCTrend(
            symbol,
            p["roc_len"],
            p["trend_len"],
            p["exit_mode"],
            p["stop_atr_mult"],
            p["max_hold_bars"],
        )
    elif fam == "BENCH_T03":
        return T03HistoricalMeanStrategy(
            min_history_bars=p.get("min_bars", 60),
            rebalance_every_bars=21,
            stop_atr_mult=1.5,
        )
    elif fam == "BENCH_T01":
        return T01TSMOMStrategy(
            lookback_bars=p.get("lookback_bars", 60),
            rebalance_every_bars=p.get("rebalance", 5),
            stop_atr_mult=1.5,
        )
    elif fam == "BENCH_BH":
        return BuyAndHoldStrategy(warmup_bars=20, stop_atr_mult=1.0)
    else:
        raise ValueError(f"Unknown family: {fam}")

    gsr_mode = spec.get("gsr_filter")
    if gsr_mode:
        return GSRFilteredStrategy(
            base, target_symbol=symbol, filter_mode=gsr_mode, ema_len=20
        )
    return base


def build_blocks(
    df: pd.DataFrame, tf: str
) -> tuple[list[tuple[pd.Timestamp, pd.Timestamp]], int]:
    """Build non-overlapping step blocks of length oos_bars; k_is = is_bars // oos_bars."""
    wf = WF_CONFIGS[tf]
    is_bars = wf["is_bars"]
    oos_bars = wf["oos_bars"]
    warmup_bars = wf["warmup_bars"]
    k_is = max(1, is_bars // oos_bars)

    ts = pd.to_datetime(df["ts"], utc=True)
    n = len(ts)
    blocks: list[tuple[pd.Timestamp, pd.Timestamp]] = []
    pos = warmup_bars
    while pos + oos_bars <= n:
        blocks.append((ts.iloc[pos], ts.iloc[pos + oos_bars - 1]))
        pos += oos_bars
    if pos < n and (n - pos) >= max(30, oos_bars // 4):
        blocks.append((ts.iloc[pos], ts.iloc[n - 1]))
    return blocks, k_is


def eval_config_on_blocks(
    *,
    symbol: str,
    timeframe: str,
    profile_name: str,
    spec: dict[str, Any],
    data: dict[str, pd.DataFrame],
    blocks: list[tuple[pd.Timestamp, pd.Timestamp]],
    k_is: int,
    spread_stress_mult: float = 1.0,
) -> dict[str, Any]:
    """Run one config across all blocks; return per-block results + stitched OOS metrics."""
    profs = load_profiles()
    prof = profs[profile_name]
    syms = list(data.keys())
    engine = build_engine(prof, timeframe, syms, spread_stress_mult=spread_stress_mult)
    warmup = WF_CONFIGS[timeframe]["warmup_bars"]
    bpy = BARS_PER_YEAR[timeframe]

    block_results = []
    for b_idx, (b_start, b_end) in enumerate(blocks):
        strat = instantiate_strategy(symbol, spec)
        res = run_warmup_window(
            engine=engine,
            data=data,
            strategy=strat,
            window_start_ts=b_start,
            window_end_ts=b_end,
            warmup_bars=warmup,
            run_id=f"{spec['config_id']}_b{b_idx}",
            call_during_warmup=False,
        )
        block_results.append(res)

    oos_blocks = block_results[k_is:]
    stitched = stitch_oos_results(oos_blocks, bars_per_year=bpy)

    # Also compute per-block Sharpe for causal WF IS-selection
    block_sharpes = [float(r.metrics.get("sharpe", 0.0)) for r in block_results]
    block_trades = [int(r.metrics.get("trade_count", 0)) for r in block_results]
    return {
        "spec": spec,
        "oos_metrics": stitched["metrics"],
        "block_sharpes": block_sharpes,
        "block_trades": block_trades,
        "oos_block_results": oos_blocks,
        "stitched_eq": stitched["equity_curve"],
    }


def run_combo(symbol: str, timeframe: str, profile_name: str) -> dict[str, Any]:
    out_file_chk = RESULTS_DIR / f"dev_{symbol}_{timeframe}_{profile_name}.json"
    if out_file_chk.exists():
        print(f"[SKIP-CACHED] {symbol} {timeframe} {profile_name}", flush=True)
        return json.loads(out_file_chk.read_text())
    t0 = time.time()
    wf = WF_CONFIGS[timeframe]
    bpy = BARS_PER_YEAR[timeframe]
    single_data_full = load_metals_data([symbol], timeframe, start_utc=wf["dev_start"])
    df_dev = single_data_full[symbol]
    df_dev = df_dev[df_dev["ts"] < HOLDOUT_START_TS].reset_index(drop=True)
    single_dev = {symbol: df_dev}

    blocks, k_is = build_blocks(df_dev, timeframe)
    n_oos_folds = len(blocks) - k_is
    oos_start_str = str(blocks[k_is][0])
    oos_end_str = str(blocks[-1][1])

    # Raw buy-and-hold return over OOS period
    oos_slice = df_dev[
        (df_dev["ts"] >= blocks[k_is][0]) & (df_dev["ts"] <= blocks[-1][1])
    ]
    raw_bh_ret = (
        float(oos_slice["close"].iloc[-1] / oos_slice["close"].iloc[0] - 1.0)
        if len(oos_slice) > 1
        else 0.0
    )
    raw_bh_rets = oos_slice["close"].pct_change().dropna().to_numpy(dtype=np.float64)
    raw_bh_sr = (
        float(np.mean(raw_bh_rets) / np.std(raw_bh_rets, ddof=1) * math.sqrt(bpy))
        if len(raw_bh_rets) > 5 and np.std(raw_bh_rets) > 1e-12
        else 0.0
    )

    specs = build_grid(symbol, timeframe)
    all_evals: list[dict[str, Any]] = []
    trial_records: list[dict[str, Any]] = []

    for spec in specs:
        ev = eval_config_on_blocks(
            symbol=symbol,
            timeframe=timeframe,
            profile_name=profile_name,
            spec=spec,
            data=single_dev,
            blocks=blocks,
            k_is=k_is,
            spread_stress_mult=1.0,
        )
        all_evals.append(ev)
        m = ev["oos_metrics"]
        trial_records.append(
            {
                "symbol": symbol,
                "timeframe": timeframe,
                "profile": profile_name,
                "family": spec["family"],
                "config_id": spec["config_id"],
                "reopened": spec["reopened"],
                "gsr_filter": None,
                "holdout_status": holdout_label(spec["family"]),
                "split": "dev_oos",
                "spread_mult": 1.0,
                "sharpe": float(m.get("sharpe", 0.0)),
                "total_return": float(m.get("total_return", 0.0)),
                "cagr": float(m.get("cagr", 0.0)),
                "max_drawdown": float(m.get("max_drawdown", 0.0)),
                "max_dd_5d": float(m.get("max_dd_5d", 0.0)),
                "max_dd_20d": float(m.get("max_dd_20d", 0.0)),
                "profit_factor": float(m.get("profit_factor", 0.0)),
                "trade_count": int(m.get("trade_count", 0)),
                "skipped_count": int(m.get("skipped_orders", 0)),
                "skip_breakdown": m.get("skip_breakdown", {}),
                "n_obs": int(m.get("n_obs", 0)),
                "skew": float(m.get("skew", 0.0)),
                "excess_kurtosis": float(m.get("excess_kurtosis", 0.0)),
                "params": spec["params"],
            }
        )

    # Causal Walk-Forward selection per family (pick best IS Sharpe on preceding k_is blocks)
    by_family: dict[str, list[dict[str, Any]]] = {}
    for ev in all_evals:
        by_family.setdefault(ev["spec"]["family"], []).append(ev)

    wf_family_summary: dict[str, Any] = {}
    for fam, fam_evals in by_family.items():
        chosen_oos_results = []
        chosen_ids = []
        for f_idx in range(k_is, len(blocks)):
            best_ev = None
            best_is_score = -1e18
            for ev in fam_evals:
                is_sr = float(np.mean(ev["block_sharpes"][f_idx - k_is : f_idx]))
                is_tr = sum(ev["block_trades"][f_idx - k_is : f_idx])
                score = is_sr if is_tr >= 3 else -999.0 + is_sr
                if score > best_is_score:
                    best_is_score = score
                    best_ev = ev
            assert best_ev is not None
            chosen_oos_results.append(best_ev["oos_block_results"][f_idx - k_is])
            chosen_ids.append(best_ev["spec"]["config_id"])
        wf_stitched = stitch_oos_results(chosen_oos_results, bars_per_year=bpy)
        wf_family_summary[fam] = {
            "wf_oos_metrics": wf_stitched["metrics"],
            "chosen_per_fold": chosen_ids,
            "reopened": fam_evals[0]["spec"]["reopened"],
            "holdout_status": holdout_label(fam),
        }

    # Benchmarks
    bench_specs = [
        {
            "family": "BENCH_T03",
            "reopened": False,
            "config_id": "BENCH_T03",
            "params": {"min_bars": 60},
        },
        {
            "family": "BENCH_T01",
            "reopened": False,
            "config_id": "BENCH_T01_DEFAULT",
            "params": {"lookback_bars": 60, "rebalance": 5},
        },
        {
            "family": "BENCH_BH",
            "reopened": False,
            "config_id": "BENCH_BUY_AND_HOLD",
            "params": {},
        },
    ]
    benchmarks: dict[str, Any] = {
        "FLAT": {
            "sharpe": 0.0,
            "total_return": 0.0,
            "max_drawdown": 0.0,
            "trade_count": 0,
        },
        "RAW_UNDERLYING_BH": {
            "sharpe": round(raw_bh_sr, 4),
            "total_return": round(raw_bh_ret, 4),
        },
    }
    for bspec in bench_specs:
        bev = eval_config_on_blocks(
            symbol=symbol,
            timeframe=timeframe,
            profile_name=profile_name,
            spec=bspec,
            data=single_dev,
            blocks=blocks,
            k_is=k_is,
            spread_stress_mult=1.0,
        )
        benchmarks[bspec["config_id"]] = bev["oos_metrics"]

    # Gold–Silver Cross-Metal Filter study on D1, H4, H1 (top config from T09, T01, MT01, VS01)
    gsr_results: list[dict[str, Any]] = []
    if timeframe in ("D1", "H4", "H1"):
        pair_data_full = load_metals_data(
            ["XAUUSD", "XAGUSD"], timeframe, start_utc=wf["dev_start"]
        )
        pair_dev = {
            k: v[v["ts"] < HOLDOUT_START_TS].reset_index(drop=True)
            for k, v in pair_data_full.items()
        }
        for base_fam in [
            "T09_DONCHIAN",
            "T01_TSMOM",
            "MT01_ROC_TREND",
            "VS01_VOL_SQUEEZE",
        ]:
            fam_list = by_family.get(base_fam, [])
            if not fam_list:
                continue
            # Pick best dev config of that family (with >= 10 trades if any)
            valid = [
                e for e in fam_list if e["oos_metrics"].get("trade_count", 0) >= 10
            ]
            top_base = max(
                valid or fam_list,
                key=lambda e: float(e["oos_metrics"].get("sharpe", -99.0)),
            )
            for gmode in ["gsr_confirm", "metal_agree"]:
                gspec = {
                    "family": top_base["spec"]["family"],
                    "reopened": True,
                    "config_id": f"{top_base['spec']['config_id']}__GSR_{gmode}",
                    "params": dict(top_base["spec"]["params"]),
                    "gsr_filter": gmode,
                }
                gev = eval_config_on_blocks(
                    symbol=symbol,
                    timeframe=timeframe,
                    profile_name=profile_name,
                    spec=gspec,
                    data=pair_dev,
                    blocks=blocks,
                    k_is=k_is,
                    spread_stress_mult=1.0,
                )
                gm = gev["oos_metrics"]
                bm = top_base["oos_metrics"]
                gsr_results.append(
                    {
                        "base_config_id": top_base["spec"]["config_id"],
                        "gsr_config_id": gspec["config_id"],
                        "gsr_mode": gmode,
                        "base_sharpe": float(bm.get("sharpe", 0.0)),
                        "gsr_sharpe": float(gm.get("sharpe", 0.0)),
                        "delta_sharpe": round(
                            float(gm.get("sharpe", 0.0)) - float(bm.get("sharpe", 0.0)),
                            4,
                        ),
                        "base_trades": int(bm.get("trade_count", 0)),
                        "gsr_trades": int(gm.get("trade_count", 0)),
                        "gsr_metrics": gm,
                        "spec": gspec,
                    }
                )
                trial_records.append(
                    {
                        "symbol": symbol,
                        "timeframe": timeframe,
                        "profile": profile_name,
                        "family": f"{gspec['family']}__GSR",
                        "config_id": gspec["config_id"],
                        "reopened": True,
                        "gsr_filter": gmode,
                        "holdout_status": "CLEAN",
                        "split": "dev_oos",
                        "spread_mult": 1.0,
                        "sharpe": float(gm.get("sharpe", 0.0)),
                        "total_return": float(gm.get("total_return", 0.0)),
                        "cagr": float(gm.get("cagr", 0.0)),
                        "max_drawdown": float(gm.get("max_drawdown", 0.0)),
                        "max_dd_5d": float(gm.get("max_dd_5d", 0.0)),
                        "max_dd_20d": float(gm.get("max_dd_20d", 0.0)),
                        "profit_factor": float(gm.get("profit_factor", 0.0)),
                        "trade_count": int(gm.get("trade_count", 0)),
                        "skipped_count": int(gm.get("skipped_orders", 0)),
                        "skip_breakdown": gm.get("skip_breakdown", {}),
                        "n_obs": int(gm.get("n_obs", 0)),
                        "skew": float(gm.get("skew", 0.0)),
                        "excess_kurtosis": float(gm.get("excess_kurtosis", 0.0)),
                        "params": gspec["params"],
                    }
                )

    # Rank top 3 configs (prefer >= 15 trades) for cost stress (1.5x, 2.0x) and regime breakdown
    valid_evals = [
        e for e in all_evals if int(e["oos_metrics"].get("trade_count", 0)) >= 15
    ]
    ranked = sorted(
        valid_evals or all_evals,
        key=lambda e: float(e["oos_metrics"].get("sharpe", -99.0)),
        reverse=True,
    )
    top_candidates = ranked[:3]

    # Also check if a GSR filtered config beat top_candidates[0]
    best_gsr = None
    if gsr_results:
        valid_gsr = [g for g in gsr_results if g["gsr_trades"] >= 15]
        if valid_gsr:
            best_gsr = max(valid_gsr, key=lambda g: g["gsr_sharpe"])

    top_diagnostics: list[dict[str, Any]] = []
    for ev in top_candidates:
        sp = ev["spec"]
        cost_stress = {"1.0x": ev["oos_metrics"]}
        for mult_lbl, mult in [("1.5x", 1.5), ("2.0x", 2.0)]:
            sev = eval_config_on_blocks(
                symbol=symbol,
                timeframe=timeframe,
                profile_name=profile_name,
                spec=sp,
                data=single_dev,
                blocks=blocks,
                k_is=k_is,
                spread_stress_mult=mult,
            )
            cost_stress[mult_lbl] = sev["oos_metrics"]
        reg = causal_regime_breakdown(df_dev, ev["stitched_eq"], bars_per_year=bpy)
        # Parameter neighbors in same family
        fam_peers = [
            {
                "config_id": p["spec"]["config_id"],
                "sharpe": round(float(p["oos_metrics"].get("sharpe", 0.0)), 4),
                "trades": int(p["oos_metrics"].get("trade_count", 0)),
            }
            for p in by_family[sp["family"]]
        ]
        top_diagnostics.append(
            {
                "spec": sp,
                "holdout_status": holdout_label(sp["family"]),
                "cost_stress": cost_stress,
                "regime_breakdown": reg,
                "family_param_sensitivity": fam_peers,
            }
        )

    # If best_gsr beats top_candidates[0], also run cost stress on best_gsr
    best_gsr_diag = None
    if best_gsr and (
        not top_candidates
        or best_gsr["gsr_sharpe"]
        > float(top_candidates[0]["oos_metrics"].get("sharpe", -99.0))
    ):
        pair_data_full = load_metals_data(
            ["XAUUSD", "XAGUSD"], timeframe, start_utc=wf["dev_start"]
        )
        pair_dev = {
            k: v[v["ts"] < HOLDOUT_START_TS].reset_index(drop=True)
            for k, v in pair_data_full.items()
        }
        gsp = best_gsr["spec"]
        cs = {"1.0x": best_gsr["gsr_metrics"]}
        for mult_lbl, mult in [("1.5x", 1.5), ("2.0x", 2.0)]:
            sev = eval_config_on_blocks(
                symbol=symbol,
                timeframe=timeframe,
                profile_name=profile_name,
                spec=gsp,
                data=pair_dev,
                blocks=blocks,
                k_is=k_is,
                spread_stress_mult=mult,
            )
            cs[mult_lbl] = sev["oos_metrics"]
        best_gsr_diag = {"spec": gsp, "holdout_status": "CLEAN", "cost_stress": cs}

    elapsed = round(time.time() - t0, 1)
    summary = {
        "symbol": symbol,
        "timeframe": timeframe,
        "profile": profile_name,
        "oos_start": oos_start_str,
        "oos_end": oos_end_str,
        "n_oos_folds": n_oos_folds,
        "n_trials_this_combo": len(trial_records),
        "elapsed_sec": elapsed,
        "benchmarks": benchmarks,
        "wf_family_summary": wf_family_summary,
        "top_diagnostics": top_diagnostics,
        "gsr_study": gsr_results,
        "best_gsr_diag": best_gsr_diag,
        "all_trials": trial_records,
    }

    RESULTS_DIR.mkdir(parents=True, exist_ok=True)
    out_file = RESULTS_DIR / f"dev_{symbol}_{timeframe}_{profile_name}.json"
    out_file.write_text(json.dumps(summary, indent=2, default=str))
    top_id = top_diagnostics[0]["spec"]["config_id"] if top_diagnostics else "NONE"
    top_sr = (
        top_diagnostics[0]["cost_stress"]["1.0x"].get("sharpe", 0.0)
        if top_diagnostics
        else 0.0
    )
    top_tr = (
        top_diagnostics[0]["cost_stress"]["1.0x"].get("trade_count", 0)
        if top_diagnostics
        else 0
    )
    print(
        f"[DONE] {symbol} {timeframe} {profile_name}: trials={len(trial_records)}, top={top_id} (SR={top_sr:+.3f}, trades={top_tr}), {elapsed}s",
        flush=True,
    )
    return summary


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--timeframes", type=str, default="D1,H4")
    parser.add_argument("--symbols", type=str, default="XAUUSD,XAGUSD")
    parser.add_argument(
        "--profiles", type=str, default="exness-standard-cent,exness-standard"
    )
    parser.add_argument("--workers", type=int, default=3)
    args = parser.parse_args()

    tfs = [x.strip() for x in args.timeframes.split(",") if x.strip()]
    syms = [x.strip() for x in args.symbols.split(",") if x.strip()]
    profs = [x.strip() for x in args.profiles.split(",") if x.strip()]

    jobs = [(s, tf, p) for tf in tfs for s in syms for p in profs]
    print(
        f"Launching {len(jobs)} combos across {args.workers} workers: {jobs}",
        flush=True,
    )

    ledger_path = OUT_DIR / "trials_ledger.jsonl"
    results = []
    if args.workers <= 1 or len(jobs) == 1:
        for s, tf, p in jobs:
            results.append(run_combo(s, tf, p))
    else:
        with ProcessPoolExecutor(max_workers=args.workers) as ex:
            futs = {ex.submit(run_combo, s, tf, p): (s, tf, p) for s, tf, p in jobs}
            for fut in as_completed(futs):
                results.append(fut.result())

    # Append trials to trials_ledger.jsonl
    with ledger_path.open("a", encoding="utf-8") as fh:
        for r in results:
            for tr in r["all_trials"]:
                fh.write(json.dumps(tr, default=str) + "\n")
    print(
        f"Appended {sum(len(r['all_trials']) for r in results)} trials to {ledger_path}",
        flush=True,
    )


if __name__ == "__main__":
    main()
