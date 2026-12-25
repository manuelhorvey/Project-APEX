"""Main Gate 3 Specialist D experiment runner (Q07, Q01 HMM, Q02 Jump Model).

Strictly causal rolling walk-forward on development period (<= 2024-12-31),
followed by one-shot evaluation on locked holdout (2025-01-01 -> end).
Logs every trial to TrialsLedger.
"""

from __future__ import annotations

import argparse
import json
import math
import os
import sys
import time
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from dataclasses import replace
from datetime import datetime
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

from apexbt import (
    BacktestConfig,
    BacktestEngine,
    BacktestResult,
    BuyAndHoldStrategy,
    EquityPoint,
    FlatCashStrategy,
    ResearchOverrides,
    SkippedOrder,
    Strategy,
    T03HistoricalMeanStrategy,
    Trade,
    TrialsLedger,
    bootstrap_sharpe_ci,
    compute_metrics,
    deflated_sharpe_ratio,
    equity_returns,
    hansens_spa_test,
    load_profile,
    load_universe,
    monte_carlo_trade_resampling,
    whites_reality_check,
)
from regime_models import CausalGaussianHMM, CausalJumpModel
from strategies import (
    Q01HMMFilteredStrategy,
    Q02JumpFilteredStrategy,
    Q07RegimeFilteredStrategy,
    WarmupGatedStrategy,
    fit_hmm_models_on_is,
    fit_jump_models_on_is,
    make_base_strategy,
)

# Broker profiles: override with APEX_PROFILES_DIR; default is relative to the repository.
PROFILES_DIR = Path(
    os.environ.get(
        "APEX_PROFILES_DIR",
        HERE.parents[3] / "research" / "brokers" / "profiles",
    )
)
PROFILES = {
    "exness-standard": str(PROFILES_DIR / "exness-standard.json"),
    "exness-standard-cent": str(PROFILES_DIR / "exness-standard-cent.json"),
}

UNIVERSES = {
    "T01": [
        "EURUSD",
        "GBPUSD",
        "USDJPY",
        "EURGBP",
        "AUDCAD",
        "NZDJPY",
        "XAUUSD",
        "BRENT",
    ],
    "BB_REV": ["EURUSD", "GBPUSD", "USDJPY", "EURGBP", "AUDCAD", "NZDJPY"],
}

HOLDOUT_START = "2025-01-01T00:00:00Z"

TF_SPECS: dict[str, dict[str, Any]] = {
    "D1": {
        "dev_start": "2011-01-01",
        "bars_per_year": 252.0,
        "is_bars": 504,
        "oos_bars": 252,
        "step_bars": 252,
        "warmup_bars": 150,
        "holdout_is_start": "2023-01-01",
        "holdout_warmup_start": "2024-05-01",
        "boot_block": 10.0,
    },
    "H4": {
        "dev_start": "2011-01-01",
        "bars_per_year": 1512.0,
        "is_bars": 3024,
        "oos_bars": 1512,
        "step_bars": 1512,
        "warmup_bars": 250,
        "holdout_is_start": "2023-01-01",
        "holdout_warmup_start": "2024-10-01",
        "boot_block": 24.0,
    },
    "H1": {
        "dev_start": "2018-01-01",
        "bars_per_year": 6048.0,
        "is_bars": 6048,
        "oos_bars": 3024,
        "step_bars": 3024,
        "warmup_bars": 250,
        "holdout_is_start": "2024-01-01",
        "holdout_warmup_start": "2024-12-01",
        "boot_block": 48.0,
    },
}

# Pre-declared parameter grids (matching PLAN.md exactly)
GRIDS: dict[str, dict[str, list[dict[str, Any]]]] = {
    "T01": {
        "Q07": [
            {"adx_thresh": 15.0, "vol_cap": 0.85},
            {"adx_thresh": 20.0, "vol_cap": 0.85},
            {"adx_thresh": 25.0, "vol_cap": 0.85},
            {"adx_thresh": 15.0, "vol_cap": 1.00},
            {"adx_thresh": 20.0, "vol_cap": 1.00},
            {"adx_thresh": 25.0, "vol_cap": 1.00},
        ],
        "Q01": [
            {"n_states": 2, "rule": "avoid_high_vol", "prob_thresh": 0.50},
            {"n_states": 2, "rule": "avoid_high_vol", "prob_thresh": 0.65},
            {"n_states": 2, "rule": "allow_high_vol", "prob_thresh": 0.50},
            {"n_states": 2, "rule": "allow_high_vol", "prob_thresh": 0.65},
            {"n_states": 3, "rule": "avoid_extreme_vol", "prob_thresh": 0.50},
            {"n_states": 3, "rule": "avoid_extreme_vol", "prob_thresh": 0.65},
        ],
        "Q02": [
            {"n_states": 2, "rule": "avoid_high_vol", "jump_penalty": 10.0},
            {"n_states": 2, "rule": "avoid_high_vol", "jump_penalty": 30.0},
            {"n_states": 2, "rule": "allow_high_vol", "jump_penalty": 10.0},
            {"n_states": 2, "rule": "allow_high_vol", "jump_penalty": 30.0},
            {"n_states": 3, "rule": "avoid_extreme_vol", "jump_penalty": 10.0},
            {"n_states": 3, "rule": "avoid_extreme_vol", "jump_penalty": 30.0},
        ],
    },
    "BB_REV": {
        "Q07": [
            {"adx_thresh": 20.0, "vol_cap": 0.65},
            {"adx_thresh": 25.0, "vol_cap": 0.65},
            {"adx_thresh": 30.0, "vol_cap": 0.65},
            {"adx_thresh": 20.0, "vol_cap": 0.80},
            {"adx_thresh": 25.0, "vol_cap": 0.80},
            {"adx_thresh": 30.0, "vol_cap": 0.80},
        ],
        "Q01": [
            {"n_states": 2, "rule": "calm_only", "prob_thresh": 0.50},
            {"n_states": 2, "rule": "calm_only", "prob_thresh": 0.65},
            {"n_states": 2, "rule": "calm_only", "prob_thresh": 0.75},
            {"n_states": 3, "rule": "calm_only", "prob_thresh": 0.50},
            {"n_states": 3, "rule": "calm_only", "prob_thresh": 0.65},
            {"n_states": 3, "rule": "avoid_extreme_vol", "prob_thresh": 0.65},
        ],
        "Q02": [
            {"n_states": 2, "rule": "calm_only", "jump_penalty": 5.0},
            {"n_states": 2, "rule": "calm_only", "jump_penalty": 15.0},
            {"n_states": 2, "rule": "calm_only", "jump_penalty": 30.0},
            {"n_states": 3, "rule": "calm_only", "jump_penalty": 10.0},
            {"n_states": 3, "rule": "calm_only", "jump_penalty": 30.0},
            {"n_states": 3, "rule": "avoid_extreme_vol", "jump_penalty": 20.0},
        ],
    },
}


def slice_by_ts(
    data: dict[str, pd.DataFrame],
    start_ts: pd.Timestamp,
    end_ts: pd.Timestamp,
) -> dict[str, pd.DataFrame]:
    out: dict[str, pd.DataFrame] = {}
    for sym, df in data.items():
        sub = df[(df["ts"] >= start_ts) & (df["ts"] <= end_ts)].reset_index(drop=True)
        if len(sub) > 0:
            out[sym] = sub
    return out


def build_candidate_strategy(
    candidate: str,
    base_name: str,
    timeframe: str,
    cfg: dict[str, Any],
    trade_start_ts: datetime | None,
    hmm_cache: dict[int, dict[str, CausalGaussianHMM]] | None = None,
    jump_cache: dict[tuple[int, float], dict[str, CausalJumpModel]] | None = None,
) -> Strategy:
    base = make_base_strategy(base_name, timeframe)
    if candidate == "BASE":
        return WarmupGatedStrategy(base, trade_start_ts=trade_start_ts)
    if candidate == "T03":
        return WarmupGatedStrategy(
            T03HistoricalMeanStrategy(
                min_history_bars=60, rebalance_every_bars=5, stop_atr_mult=1.0
            ),
            trade_start_ts=trade_start_ts,
        )
    if candidate == "BH":
        return WarmupGatedStrategy(
            BuyAndHoldStrategy(stop_atr_mult=1.0), trade_start_ts=trade_start_ts
        )
    if candidate == "FLAT":
        return WarmupGatedStrategy(FlatCashStrategy(), trade_start_ts=trade_start_ts)
    if candidate == "Q07":
        mode = "trend" if base_name == "T01" else "reversion"
        return Q07RegimeFilteredStrategy(
            base_strategy=base,
            mode=mode,
            adx_thresh=float(cfg["adx_thresh"]),
            vol_cap=float(cfg["vol_cap"]),
            trade_start_ts=trade_start_ts,
        )
    if candidate == "Q01":
        assert hmm_cache is not None
        models = hmm_cache[int(cfg["n_states"])]
        return Q01HMMFilteredStrategy(
            base_strategy=base,
            fitted_models=models,
            rule=str(cfg["rule"]),
            prob_thresh=float(cfg["prob_thresh"]),
            trade_start_ts=trade_start_ts,
        )
    if candidate == "Q02":
        assert jump_cache is not None
        models = jump_cache[(int(cfg["n_states"]), float(cfg["jump_penalty"]))]
        return Q02JumpFilteredStrategy(
            base_strategy=base,
            fitted_models=models,
            rule=str(cfg["rule"]),
            trade_start_ts=trade_start_ts,
        )
    raise ValueError(f"Unknown candidate: {candidate}")


def trim_result_to_window(
    res: BacktestResult, start_ts: datetime
) -> tuple[list[EquityPoint], list[Trade], list[SkippedOrder]]:
    """Keep strictly points/trades/skips with ts >= start_ts (removes warmup flat prefix)."""
    eq = [p for p in res.equity_curve if p.ts >= start_ts]
    tr = [t for t in res.trades if t.entry_ts >= start_ts]
    sk = [s for s in res.skipped if s.ts >= start_ts]
    return eq, tr, sk


def stitch_fold_outputs(
    fold_outputs: list[
        tuple[list[EquityPoint], list[Trade], list[SkippedOrder], dict[str, float]]
    ],
    initial_equity: float,
    bars_per_year: float,
) -> tuple[
    list[EquityPoint], np.ndarray, list[Trade], list[SkippedOrder], dict[str, Any]
]:
    """Compound fold equity curves cleanly into a single continuous OOS equity curve & metrics."""
    stitched_eq: list[EquityPoint] = []
    stitched_trades: list[Trade] = []
    stitched_skipped: list[SkippedOrder] = []
    cur_equity = initial_equity
    total_switches = 0.0
    total_obs = 0.0
    total_active = 0.0

    for eq, tr, sk, rstats in fold_outputs:
        if not eq:
            continue
        start_eq = eq[0].equity_usd if eq[0].equity_usd > 0 else initial_equity
        scale = cur_equity / start_eq
        for p in eq:
            stitched_eq.append(
                EquityPoint(
                    ts=p.ts,
                    balance_usd=p.balance_usd * scale,
                    equity_usd=p.equity_usd * scale,
                    open_positions=p.open_positions,
                    open_risk_usd=p.open_risk_usd * scale,
                    daily_dd_pct=p.daily_dd_pct,
                    halted=p.halted,
                )
            )
        cur_equity = stitched_eq[-1].equity_usd
        stitched_trades.extend(tr)
        stitched_skipped.extend(sk)
        total_switches += rstats.get("regime_switches", 0.0)
        total_obs += rstats.get("regime_obs", 0.0)
        total_active += rstats.get("regime_active_frac", 0.0) * rstats.get(
            "regime_obs", 0.0
        )

    metrics = compute_metrics(
        equity_curve=stitched_eq,
        trades=stitched_trades,
        skipped=stitched_skipped,
        initial_equity=initial_equity,
        bars_per_year=bars_per_year,
    )
    metrics["regime_switches"] = total_switches
    metrics["switches_per_100_bars"] = (
        (100.0 * total_switches / total_obs) if total_obs > 0 else 0.0
    )
    metrics["regime_active_frac"] = (total_active / total_obs) if total_obs > 0 else 1.0
    rets = equity_returns(stitched_eq)
    return stitched_eq, rets, stitched_trades, stitched_skipped, metrics


def is_selection_score(res: BacktestResult) -> float:
    sh = float(res.metrics.get("sharpe", -999.0))
    if not math.isfinite(sh):
        sh = -999.0
    n_tr = int(res.metrics.get("trade_count", 0))
    if n_tr < 5:
        return -1000.0 + sh
    return sh


def config_key(cfg: dict[str, Any]) -> str:
    return json.dumps(cfg, sort_keys=True)


def _fit_fold_worker(
    args: tuple[dict[str, pd.DataFrame], list[int], list[tuple[int, float]]],
) -> tuple[
    dict[int, dict[str, CausalGaussianHMM]],
    dict[tuple[int, float], dict[str, CausalJumpModel]],
]:
    is_data, hmm_ks, jump_pairs = args
    h_map = {k: fit_hmm_models_on_is(is_data, n_states=k, seed=42) for k in hmm_ks}
    j_map = {
        (k, lam): fit_jump_models_on_is(is_data, n_states=k, jump_penalty=lam, seed=42)
        for k, lam in jump_pairs
    }
    return h_map, j_map


def run_tf(timeframe: str, bases: list[str]) -> None:
    spec = TF_SPECS[timeframe]
    bars_per_year = float(spec["bars_per_year"])
    holdout_ts = pd.Timestamp(HOLDOUT_START, tz="UTC")
    ledger = TrialsLedger(HERE / "trials_ledger.jsonl")
    overrides = ResearchOverrides(volume_step_fallback=0.01)

    profiles_loaded = {
        pid: load_profile(ppath, overrides=overrides) for pid, ppath in PROFILES.items()
    }

    for base_name in bases:
        t0_all = time.time()
        syms = UNIVERSES[base_name]
        print(
            f"\n================ {base_name} | {timeframe} | {len(syms)} symbols ================",
            flush=True,
        )
        full_data = load_universe(syms, timeframe, start_utc=spec["dev_start"])
        all_ts = sorted(
            set().union(
                *(pd.DatetimeIndex(df["ts"]).tolist() for df in full_data.values())
            )
        )
        dev_ts = [t for t in all_ts if t < holdout_ts]
        holdout_ts_list = [t for t in all_ts if t >= holdout_ts]
        print(
            f"Loaded dev_ts={len(dev_ts)} ({dev_ts[0].date()}..{dev_ts[-1].date()}), holdout_ts={len(holdout_ts_list)} ({holdout_ts_list[0].date()}..{holdout_ts_list[-1].date()})",
            flush=True,
        )

        # Build rolling WF fold boundaries
        folds_meta: list[dict[str, Any]] = []
        is_start_idx = 0
        is_end_idx = int(spec["is_bars"])
        oos_bars = int(spec["oos_bars"])
        step_bars = int(spec["step_bars"])
        warmup_bars = int(spec["warmup_bars"])
        while is_end_idx + oos_bars <= len(dev_ts):
            is_t0 = dev_ts[is_start_idx]
            is_t1 = dev_ts[is_end_idx - 1]
            warm_t0 = dev_ts[max(0, is_end_idx - warmup_bars)]
            oos_t0 = dev_ts[is_end_idx]
            oos_t1 = dev_ts[is_end_idx + oos_bars - 1]
            folds_meta.append(
                {
                    "fold_idx": len(folds_meta),
                    "is_t0": is_t0,
                    "is_t1": is_t1,
                    "warm_t0": warm_t0,
                    "oos_t0": oos_t0,
                    "oos_t1": oos_t1,
                }
            )
            is_start_idx += step_bars
            is_end_idx += step_bars

        print(f"Constructed {len(folds_meta)} rolling WF folds.", flush=True)

        # Pre-fit HMM and Jump models ONCE per fold (shared across both profiles!)
        hmm_states_needed = sorted(
            {int(c["n_states"]) for c in GRIDS[base_name]["Q01"]}
        )
        jump_pairs_needed = sorted(
            {
                (int(c["n_states"]), float(c["jump_penalty"]))
                for c in GRIDS[base_name]["Q02"]
            }
        )

        fold_models_hmm: list[dict[int, dict[str, CausalGaussianHMM]]] = []
        fold_models_jump: list[dict[tuple[int, float], dict[str, CausalJumpModel]]] = []
        fold_slices: list[tuple[dict[str, pd.DataFrame], dict[str, pd.DataFrame]]] = []

        t_fit0 = time.time()
        for fm in folds_meta:
            is_data = slice_by_ts(full_data, fm["is_t0"], fm["is_t1"])
            oos_warm_data = slice_by_ts(full_data, fm["warm_t0"], fm["oos_t1"])
            fold_slices.append((is_data, oos_warm_data))

        worker_args = [
            (is_d, hmm_states_needed, jump_pairs_needed) for is_d, _ in fold_slices
        ]
        with ProcessPoolExecutor(max_workers=6) as ex:
            fitted = list(ex.map(_fit_fold_worker, worker_args))
        for h_map, j_map in fitted:
            fold_models_hmm.append(h_map)
            fold_models_jump.append(j_map)
        print(
            f"Fitted HMM & Jump models across {len(folds_meta)} folds in {time.time() - t_fit0:.1f}s",
            flush=True,
        )

        # Pre-fit final IS models for ONE-SHOT HOLDOUT (strictly on <= 2024-12-31!)
        ho_is_data = slice_by_ts(
            full_data, pd.Timestamp(spec["holdout_is_start"], tz="UTC"), dev_ts[-1]
        )
        ho_warm_data = slice_by_ts(
            full_data,
            pd.Timestamp(spec["holdout_warmup_start"], tz="UTC"),
            holdout_ts_list[-1],
        )
        ho_hmm = {
            k: fit_hmm_models_on_is(ho_is_data, n_states=k, seed=42)
            for k in hmm_states_needed
        }
        ho_jump = {
            (k, lam): fit_jump_models_on_is(
                ho_is_data, n_states=k, jump_penalty=lam, seed=42
            )
            for k, lam in jump_pairs_needed
        }

        for profile_id, profile in profiles_loaded.items():
            t_p0 = time.time()
            bt_cfg = BacktestConfig(timeframe=timeframe, bars_per_year=bars_per_year)
            engine = BacktestEngine(profile=profile, config=bt_cfg)
            print(
                f"\n--- Profile: {profile_id} ({base_name} {timeframe}) ---", flush=True
            )

            # 1. Run BASE and benchmarks (T03, BH, FLAT) across OOS folds
            oos_rets_map: dict[str, np.ndarray] = {}
            oos_metrics_map: dict[str, dict[str, Any]] = {}
            oos_curves_map: dict[str, list[dict[str, Any]]] = {}
            oos_trades_map: dict[str, list[Trade]] = {}

            for bname in ["BASE", "T03", "BH", "FLAT"]:
                fold_outs = []
                for fm, (_, oos_warm) in zip(folds_meta, fold_slices):
                    strat = build_candidate_strategy(
                        bname, base_name, timeframe, {}, fm["oos_t0"].to_pydatetime()
                    )
                    res = engine.run(
                        oos_warm,
                        strat,
                        run_id=f"{base_name}_{timeframe}_{profile_id}_{bname}_f{fm['fold_idx']}",
                    )
                    ledger.record(res, split="oos", bars_per_year=bars_per_year)
                    eq, tr, sk = trim_result_to_window(
                        res, fm["oos_t0"].to_pydatetime()
                    )
                    fold_outs.append((eq, tr, sk, {}))
                st_eq, st_rets, st_tr, _, st_met = stitch_fold_outputs(
                    fold_outs, bt_cfg.risk.initial_equity_usd, bars_per_year
                )
                oos_rets_map[bname] = st_rets
                oos_metrics_map[bname] = st_met
                oos_trades_map[bname] = st_tr
                oos_curves_map[bname] = [
                    {"ts": p.ts.isoformat(), "eq": round(p.equity_usd, 4)}
                    for p in st_eq
                ]
                print(
                    f"  {bname:6s} OOS: Sharpe={st_met['sharpe']:+.3f} CAGR={st_met['cagr'] * 100:+.2f}% "
                    f"DD={st_met['max_drawdown'] * 100:.2f}% Trades={st_met['trade_count']} Skips={st_met['skipped_total']}",
                    flush=True,
                )

            # 2. Run Walk-Forward for Q07, Q01, Q02
            candidate_reports: dict[str, Any] = {}
            for cand in ["Q07", "Q01", "Q02"]:
                grid = GRIDS[base_name][cand]
                fold_outs = []
                selected_cfgs: list[dict[str, Any]] = []
                n_cand_trials = 0

                for fm, (is_data, oos_warm), h_map, j_map in zip(
                    folds_meta, fold_slices, fold_models_hmm, fold_models_jump
                ):
                    best_cfg = grid[0]
                    best_score = -1e9
                    for idx_c, cfg in enumerate(grid):
                        strat_is = build_candidate_strategy(
                            cand,
                            base_name,
                            timeframe,
                            cfg,
                            None,
                            hmm_cache=h_map,
                            jump_cache=j_map,
                        )
                        res_is = engine.run(
                            is_data,
                            strat_is,
                            run_id=f"{base_name}_{timeframe}_{profile_id}_{cand}_f{fm['fold_idx']}_is{idx_c}",
                        )
                        ledger.record(
                            res_is, split="in_sample", bars_per_year=bars_per_year
                        )
                        n_cand_trials += 1
                        sc = is_selection_score(res_is)
                        if sc > best_score:
                            best_score = sc
                            best_cfg = cfg

                    selected_cfgs.append(best_cfg)
                    strat_oos = build_candidate_strategy(
                        cand,
                        base_name,
                        timeframe,
                        best_cfg,
                        fm["oos_t0"].to_pydatetime(),
                        hmm_cache=h_map,
                        jump_cache=j_map,
                    )
                    res_oos = engine.run(
                        oos_warm,
                        strat_oos,
                        run_id=f"{base_name}_{timeframe}_{profile_id}_{cand}_f{fm['fold_idx']}_oos",
                    )
                    ledger.record(res_oos, split="oos", bars_per_year=bars_per_year)
                    n_cand_trials += 1
                    eq, tr, sk = trim_result_to_window(
                        res_oos, fm["oos_t0"].to_pydatetime()
                    )
                    rstats = (
                        strat_oos.regime_stats()
                        if hasattr(strat_oos, "regime_stats")
                        else {}
                    )
                    fold_outs.append((eq, tr, sk, rstats))

                st_eq, st_rets, st_tr, _, st_met = stitch_fold_outputs(
                    fold_outs, bt_cfg.risk.initial_equity_usd, bars_per_year
                )
                oos_rets_map[cand] = st_rets
                oos_metrics_map[cand] = st_met
                oos_trades_map[cand] = st_tr
                oos_curves_map[cand] = [
                    {"ts": p.ts.isoformat(), "eq": round(p.equity_usd, 4)}
                    for p in st_eq
                ]

                # Modal selected config from dev WF (purely IS-derived!)
                modal_key, modal_cnt = Counter(
                    config_key(c) for c in selected_cfgs
                ).most_common(1)[0]
                modal_cfg = json.loads(modal_key)

                # Statistical validation: DSR, MC DD p95, Bootstrap Sharpe CI
                dsr_res = deflated_sharpe_ratio(
                    observed_sr=float(st_met["sharpe"]),
                    n_trials=max(1, n_cand_trials),
                    n_obs=max(2, len(st_rets)),
                    skew=float(st_met["skewness"]),
                    excess_kurtosis=float(st_met["excess_kurtosis"]),
                    annualized=True,
                    bars_per_year=bars_per_year,
                )
                mc_res = monte_carlo_trade_resampling(
                    st_tr,
                    initial_equity=bt_cfg.risk.initial_equity_usd,
                    n_iter=1000,
                    seed=42,
                )
                bci_res = bootstrap_sharpe_ci(
                    st_rets,
                    bars_per_year=bars_per_year,
                    n_boot=1000,
                    avg_block_len=float(spec["boot_block"]),
                    seed=42,
                )

                # Reality Check & Hansen SPA vs BASE, T03, FLAT (and vs Q07 for Q01/Q02)
                def _rc_spa(bench_key: str) -> dict[str, float]:
                    b_r = oos_rets_map[bench_key]
                    n_min = min(len(st_rets), len(b_r))
                    if n_min < 20:
                        return {
                            "rc_p": 1.0,
                            "spa_p_upper": 1.0,
                            "spa_p_consistent": 1.0,
                        }
                    rc = whites_reality_check(
                        st_rets[:n_min],
                        b_r[:n_min],
                        n_boot=1000,
                        avg_block_len=float(spec["boot_block"]),
                        seed=42,
                    )
                    spa = hansens_spa_test(
                        st_rets[:n_min],
                        b_r[:n_min],
                        n_boot=1000,
                        avg_block_len=float(spec["boot_block"]),
                        seed=42,
                    )
                    return {
                        "rc_p": float(rc.p_value),
                        "spa_p_upper": float(spa.p_upper),
                        "spa_p_consistent": float(spa.p_consistent),
                    }

                tests_vs = {
                    "vs_BASE": _rc_spa("BASE"),
                    "vs_T03": _rc_spa("T03"),
                    "vs_FLAT": _rc_spa("FLAT"),
                }
                if cand in ("Q01", "Q02"):
                    tests_vs["vs_Q07"] = _rc_spa("Q07")

                # Cost sensitivity (1.0x, 1.5x, 2.0x) on OOS folds using modal_cfg
                cost_sens: dict[str, dict[str, Any]] = {}
                for mult in (1.0, 1.5, 2.0):
                    eng_c = BacktestEngine(
                        profile=profile,
                        config=replace(
                            bt_cfg, costs=replace(bt_cfg.costs, spread_stress_mult=mult)
                        ),
                    )
                    c_outs = []
                    for fm, (_, oos_warm), h_map, j_map in zip(
                        folds_meta, fold_slices, fold_models_hmm, fold_models_jump
                    ):
                        strat_c = build_candidate_strategy(
                            cand,
                            base_name,
                            timeframe,
                            modal_cfg,
                            fm["oos_t0"].to_pydatetime(),
                            hmm_cache=h_map,
                            jump_cache=j_map,
                        )
                        rc = eng_c.run(
                            oos_warm,
                            strat_c,
                            run_id=f"{base_name}_{timeframe}_{profile_id}_{cand}_cost{mult}_f{fm['fold_idx']}",
                        )
                        ledger.record(
                            rc, split="sensitivity", bars_per_year=bars_per_year
                        )
                        eq, tr, sk = trim_result_to_window(
                            rc, fm["oos_t0"].to_pydatetime()
                        )
                        rstats = (
                            strat_c.regime_stats()
                            if hasattr(strat_c, "regime_stats")
                            else {}
                        )
                        c_outs.append((eq, tr, sk, rstats))
                    _, _, _, _, c_met = stitch_fold_outputs(
                        c_outs, bt_cfg.risk.initial_equity_usd, bars_per_year
                    )
                    cost_sens[f"{mult}x"] = {
                        "sharpe": c_met["sharpe"],
                        "cagr": c_met["cagr"],
                        "max_drawdown": c_met["max_drawdown"],
                        "trade_count": c_met["trade_count"],
                        "profit_factor": c_met["profit_factor"],
                    }

                # Parameter sensitivity: all 6 configs on OOS folds
                param_sens: list[dict[str, Any]] = []
                for idx_c, cfg in enumerate(grid):
                    p_outs = []
                    for fm, (_, oos_warm), h_map, j_map in zip(
                        folds_meta, fold_slices, fold_models_hmm, fold_models_jump
                    ):
                        strat_p = build_candidate_strategy(
                            cand,
                            base_name,
                            timeframe,
                            cfg,
                            fm["oos_t0"].to_pydatetime(),
                            hmm_cache=h_map,
                            jump_cache=j_map,
                        )
                        rp = engine.run(
                            oos_warm,
                            strat_p,
                            run_id=f"{base_name}_{timeframe}_{profile_id}_{cand}_ps{idx_c}_f{fm['fold_idx']}",
                        )
                        ledger.record(
                            rp, split="sensitivity", bars_per_year=bars_per_year
                        )
                        eq, tr, sk = trim_result_to_window(
                            rp, fm["oos_t0"].to_pydatetime()
                        )
                        rstats = (
                            strat_p.regime_stats()
                            if hasattr(strat_p, "regime_stats")
                            else {}
                        )
                        p_outs.append((eq, tr, sk, rstats))
                    _, _, _, _, p_met = stitch_fold_outputs(
                        p_outs, bt_cfg.risk.initial_equity_usd, bars_per_year
                    )
                    param_sens.append(
                        {
                            "cfg": cfg,
                            "sharpe": p_met["sharpe"],
                            "cagr": p_met["cagr"],
                            "max_drawdown": p_met["max_drawdown"],
                            "trade_count": p_met["trade_count"],
                            "switches_per_100_bars": p_met["switches_per_100_bars"],
                            "regime_active_frac": p_met["regime_active_frac"],
                        }
                    )

                # ONE-SHOT LOCKED HOLDOUT (2025-01-01 -> end) using modal_cfg
                strat_ho = build_candidate_strategy(
                    cand,
                    base_name,
                    timeframe,
                    modal_cfg,
                    holdout_ts.to_pydatetime(),
                    hmm_cache=ho_hmm,
                    jump_cache=ho_jump,
                )
                res_ho = engine.run(
                    ho_warm_data,
                    strat_ho,
                    run_id=f"{base_name}_{timeframe}_{profile_id}_{cand}_HOLDOUT",
                )
                ledger.record(res_ho, split="holdout", bars_per_year=bars_per_year)
                ho_eq, ho_tr, ho_sk = trim_result_to_window(
                    res_ho, holdout_ts.to_pydatetime()
                )
                ho_rstats = (
                    strat_ho.regime_stats() if hasattr(strat_ho, "regime_stats") else {}
                )
                ho_met = compute_metrics(
                    ho_eq, ho_tr, ho_sk, bt_cfg.risk.initial_equity_usd, bars_per_year
                )
                ho_met.update(ho_rstats)

                candidate_reports[cand] = {
                    "modal_cfg": modal_cfg,
                    "modal_fold_count": modal_cnt,
                    "n_folds": len(folds_meta),
                    "n_trials_cand": n_cand_trials,
                    "oos_metrics": st_met,
                    "dsr": float(dsr_res.dsr),
                    "dsr_expected_max_sr": float(dsr_res.expected_max_sr),
                    "mc_dd_p95": float(mc_res.max_dd_p95),
                    "mc_dd_median": float(mc_res.max_dd_p50),
                    "bootstrap_sharpe_ci": [
                        float(bci_res.ci_low),
                        float(bci_res.ci_high),
                    ],
                    "tests": tests_vs,
                    "cost_sensitivity": cost_sens,
                    "param_sensitivity": param_sens,
                    "holdout_metrics": ho_met,
                }
                print(
                    f"  {cand:6s} OOS: Sharpe={st_met['sharpe']:+.3f} (Base={oos_metrics_map['BASE']['sharpe']:+.3f}) "
                    f"CAGR={st_met['cagr'] * 100:+.2f}% DD={st_met['max_drawdown'] * 100:.2f}% "
                    f"Trades={st_met['trade_count']} Sw/100={st_met['switches_per_100_bars']:.2f} "
                    f"DSR={dsr_res.dsr:.3f} RC_vsBase={tests_vs['vs_BASE']['rc_p']:.3f} "
                    f"| HO: Sharpe={ho_met['sharpe']:+.3f} CAGR={ho_met['cagr'] * 100:+.2f}%",
                    flush=True,
                )

            # One-shot holdout for BASE and benchmarks too (apples-to-apples holdout comparison)
            holdout_benchmarks: dict[str, dict[str, Any]] = {}
            for bname in ["BASE", "T03", "BH", "FLAT"]:
                strat_bho = build_candidate_strategy(
                    bname, base_name, timeframe, {}, holdout_ts.to_pydatetime()
                )
                res_bho = engine.run(
                    ho_warm_data,
                    strat_bho,
                    run_id=f"{base_name}_{timeframe}_{profile_id}_{bname}_HOLDOUT",
                )
                ledger.record(res_bho, split="holdout", bars_per_year=bars_per_year)
                beq, btr, bsk = trim_result_to_window(
                    res_bho, holdout_ts.to_pydatetime()
                )
                holdout_benchmarks[bname] = compute_metrics(
                    beq, btr, bsk, bt_cfg.risk.initial_equity_usd, bars_per_year
                )

            # Save result JSON & curves JSON incrementally
            out_obj = {
                "base": base_name,
                "timeframe": timeframe,
                "profile": profile_id,
                "symbols": syms,
                "dev_range": [dev_ts[0].isoformat(), dev_ts[-1].isoformat()],
                "holdout_range": [
                    holdout_ts_list[0].isoformat(),
                    holdout_ts_list[-1].isoformat(),
                ],
                "n_folds": len(folds_meta),
                "benchmarks_oos": {
                    k: oos_metrics_map[k] for k in ["BASE", "T03", "BH", "FLAT"]
                },
                "benchmarks_holdout": holdout_benchmarks,
                "candidates": candidate_reports,
            }
            res_path = HERE / "results" / f"{base_name}_{timeframe}_{profile_id}.json"
            res_path.write_text(json.dumps(out_obj, indent=2, default=str))

            curves_path = (
                HERE / "results" / f"{base_name}_{timeframe}_{profile_id}_curves.json"
            )
            curves_path.write_text(json.dumps(oos_curves_map))
            print(f"Saved {res_path.name} in {time.time() - t_p0:.1f}s", flush=True)

        print(
            f"Finished {base_name} | {timeframe} in {time.time() - t0_all:.1f}s",
            flush=True,
        )


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--tf", required=True, choices=["D1", "H4", "H1"])
    ap.add_argument("--bases", nargs="+", default=["T01", "BB_REV"])
    args = ap.parse_args()
    run_tf(args.tf, args.bases)


if __name__ == "__main__":
    main()
