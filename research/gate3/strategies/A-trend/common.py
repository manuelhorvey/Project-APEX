"""Shared utilities for Project APEX Gate 3 Specialist A (Trend & Breakout)."""

from __future__ import annotations

import itertools
import json
import math
import os
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
from apexbt import (
    BacktestConfig,
    BacktestEngine,
    BacktestResult,
    BrokerProfile,
    CostConfig,
    EquityPoint,
    ResearchOverrides,
    Strategy,
    SwapRateConfig,
    TrialsLedger,
    bootstrap_sharpe_ci,
    deflated_sharpe_ratio,
    equity_returns,
    hansens_spa_test,
    load_profile,
    load_universe,
    monte_carlo_trade_resampling,
    whites_reality_check,
)
from apexbt.metrics import compute_metrics
from strategies import WarmupGatedStrategy

# Paths: override with APEX_DATA_ROOT / APEX_PROFILES_DIR; defaults are relative to the repository.
_HERE = Path(__file__).resolve().parent
_REPO_ROOT = _HERE.parents[3]
PROFILES_DIR = Path(
    os.environ.get(
        "APEX_PROFILES_DIR", _REPO_ROOT / "research" / "brokers" / "profiles"
    )
)
DATA_ROOT = Path(
    os.environ.get("APEX_DATA_ROOT", _REPO_ROOT / "research" / "gate3" / "data")
)
SPREADS_DIR = DATA_ROOT / "parquet" / "spreads"
OUT_DIR = _HERE
RESULTS_DIR = OUT_DIR / "results"
RESULTS_DIR.mkdir(parents=True, exist_ok=True)

HOLDOUT_START_STR = "2025-01-01T00:00:00Z"
HOLDOUT_START_TS = pd.Timestamp(HOLDOUT_START_STR)

OVERRIDES = ResearchOverrides(volume_step_fallback=0.01)

STANDARD_SYMBOLS = [
    "EURUSD",
    "GBPUSD",
    "USDJPY",
    "USDCHF",
    "AUDUSD",
    "NZDUSD",
    "USDCAD",
    "EURGBP",
    "GBPJPY",
    "EURJPY",
    "AUDJPY",
    "AUDCAD",
    "GBPCHF",
    "CHFJPY",
    "NZDJPY",
    "XAUUSD",
    "XAGUSD",
    "WTI",
    "BRENT",
    "NATGAS",
    "BTCUSD",
]

CENT_SYMBOLS = [s for s in STANDARD_SYMBOLS if s != "NATGAS"]

BARS_PER_YEAR = {
    "D1": 252.0,
    "H4": 1512.0,
    "H1": 6048.0,
}

BTC_BARS_PER_YEAR = {
    "D1": 365.0,
    "H4": 2190.0,
    "H1": 8760.0,
}


def load_profiles() -> dict[str, BrokerProfile]:
    return {
        "exness-standard-cent": load_profile(
            PROFILES_DIR / "exness-standard-cent.json", overrides=OVERRIDES
        ),
        "exness-standard": load_profile(
            PROFILES_DIR / "exness-standard.json", overrides=OVERRIDES
        ),
    }


def build_cost_config(
    symbols: list[str],
    spread_stress_mult: float = 1.0,
    btc_zero_swap: bool = False,
) -> CostConfig:
    """Build conservative CostConfig with documented symmetric financing drag."""
    swaps: dict[str, SwapRateConfig] = {}
    for sym in symbols:
        if sym == "BTCUSD":
            markup = 0.0 if btc_zero_swap else 0.05
        else:
            markup = 0.015
        swaps[sym] = SwapRateConfig(
            mode="rate_diff",
            base_rate_annual=0.0,
            quote_rate_annual=0.0,
            broker_markup_annual=markup,
        )
    return CostConfig(spread_stress_mult=spread_stress_mult, swaps=swaps)


def load_data_with_spreads(
    symbols: list[str],
    timeframe: str,
    start_utc: str | None = None,
) -> dict[str, pd.DataFrame]:
    """Load OHLC universe and merge tick-derived spread sidecars conservatively.

    Where a spread sidecar exists (8 majors/XAUUSD on D1/H1), use
    max(tick_spread_median, default_exness_spread) so news spikes are captured
    without artificially shrinking retail Exness spreads below baseline.
    """
    raw_data = load_universe(symbols, timeframe, data_root=DATA_ROOT)
    defaults = CostConfig().default_spread_price_units
    start_ts = pd.Timestamp(start_utc) if start_utc is not None else None

    out: dict[str, pd.DataFrame] = {}
    for sym, df in raw_data.items():
        df = df.copy()
        df["ts"] = pd.to_datetime(df["ts"], utc=True).astype("datetime64[ns, UTC]")
        if start_ts is not None:
            df = df[df["ts"] >= start_ts].reset_index(drop=True)
        if len(df) == 0:
            continue

        # Merge tick spread sidecar if available for this symbol/timeframe
        sidecar = SPREADS_DIR / sym / f"{sym}_{timeframe}_spread.parquet"
        if sidecar.exists():
            sp_df = pd.read_parquet(sidecar)[["ts", "spread_median"]]
            sp_df["ts"] = pd.to_datetime(sp_df["ts"], utc=True).astype(
                "datetime64[ns, UTC]"
            )
            merged = df.merge(sp_df, on="ts", how="left")
            base_sp = float(defaults.get(sym, 0.0))
            eff = merged["spread_median"].fillna(base_sp).clip(lower=base_sp)
            merged["spread"] = eff.astype(np.float64)
            df = merged.drop(columns=["spread_median"])
        out[sym] = df
    return out


def slice_by_ts(
    data: dict[str, pd.DataFrame],
    start_ts: pd.Timestamp | None,
    end_ts: pd.Timestamp | None,
) -> dict[str, pd.DataFrame]:
    out: dict[str, pd.DataFrame] = {}
    for sym, df in data.items():
        mask = pd.Series(True, index=df.index)
        if start_ts is not None:
            mask &= df["ts"] >= start_ts
        if end_ts is not None:
            mask &= df["ts"] <= end_ts
        sub = df[mask].reset_index(drop=True)
        if len(sub) > 0:
            out[sym] = sub
    return out


def expand_grid(grid: dict[str, list[Any]]) -> list[dict[str, Any]]:
    if not grid:
        return [{}]
    keys = list(grid.keys())
    return [
        dict(zip(keys, vals, strict=True))
        for vals in itertools.product(*(grid[k] for k in keys))
    ]


def run_warmup_window(
    *,
    engine: BacktestEngine,
    data: dict[str, pd.DataFrame],
    strategy: Strategy,
    window_start_ts: pd.Timestamp,
    window_end_ts: pd.Timestamp,
    warmup_bars: int,
    run_id: str,
    call_during_warmup: bool = False,
) -> BacktestResult:
    """Run strategy on [window_start_ts, window_end_ts] with strictly causal pre-window warmup."""
    # Slice each symbol to include up to warmup_bars before window_start_ts
    sub_data: dict[str, pd.DataFrame] = {}
    for sym, df in data.items():
        in_win = df[df["ts"] <= window_end_ts]
        if len(in_win) == 0:
            continue
        pre = in_win[in_win["ts"] < window_start_ts]
        act = in_win[in_win["ts"] >= window_start_ts]
        if len(act) == 0:
            continue
        if warmup_bars > 0 and len(pre) > warmup_bars:
            pre = pre.iloc[-warmup_bars:]
        combined = pd.concat([pre, act], ignore_index=True)
        sub_data[sym] = combined

    gated = WarmupGatedStrategy(
        inner=strategy,
        active_from_ts=window_start_ts.to_pydatetime(),
        call_during_warmup=call_during_warmup,
    )
    full_res = engine.run(sub_data, gated, run_id=run_id)

    # Slice equity_curve, trades, skipped strictly to >= window_start_ts
    start_dt = window_start_ts.to_pydatetime()
    eq = [pt for pt in full_res.equity_curve if pt.ts >= start_dt]
    trades = [t for t in full_res.trades if t.entry_ts >= start_dt]
    skipped = [s for s in full_res.skipped if s.ts >= start_dt]

    metrics = compute_metrics(
        equity_curve=eq,
        trades=trades,
        skipped=skipped,
        initial_equity=engine.config.risk.initial_equity_usd,
        bars_per_year=engine.config.bars_per_year,
    )
    return BacktestResult(
        run_id=full_res.run_id,
        strategy_name=full_res.strategy_name,
        profile_id=full_res.profile_id,
        timeframe=full_res.timeframe,
        symbols=full_res.symbols,
        params=full_res.params,
        trades=trades,
        skipped=skipped,
        equity_curve=eq,
        metrics=metrics,
        metadata=full_res.metadata,
    )


@dataclass
class StitchedWFResult:
    folds: list[dict[str, Any]]
    oos_equity_curve: list[EquityPoint]
    oos_returns: np.ndarray
    oos_trades: list[Any]
    oos_skipped: list[Any]
    stitched_metrics: dict[str, Any]
    n_is_trials: int
    holdout_bars_excluded: int
    most_selected_params: dict[str, Any]


def run_warmup_walk_forward(
    *,
    data: dict[str, pd.DataFrame],
    profile: BrokerProfile,
    bt_config: BacktestConfig,
    is_bars: int,
    oos_bars: int,
    step_bars: int,
    warmup_bars: int,
    strategy_builder: Callable[[dict[str, Any]], Strategy],
    param_grid: dict[str, list[Any]],
    ledger: TrialsLedger | None = None,
    call_during_warmup: bool = False,
    selection_metric: str = "sharpe",
    dev_start_utc: str | None = None,
) -> StitchedWFResult:
    """Rolling walk-forward with pre-window causal warmup and locked 2025+ holdout."""
    all_ts = sorted(
        set().union(*(pd.DatetimeIndex(df["ts"]).tolist() for df in data.values()))
    )
    dev_ts = [t for t in all_ts if t < HOLDOUT_START_TS]
    holdout_excluded = len(all_ts) - len(dev_ts)

    if dev_start_utc is not None:
        d0 = pd.Timestamp(dev_start_utc)
        dev_ts = [t for t in dev_ts if t >= d0]

    param_combos = expand_grid(param_grid)
    engine = BacktestEngine(profile=profile, config=bt_config)

    folds_meta: list[dict[str, Any]] = []
    stitched_eq: list[EquityPoint] = []
    stitched_rets: list[float] = []
    stitched_trades: list[Any] = []
    stitched_skipped: list[Any] = []
    param_counts: dict[str, int] = {}
    param_lookup: dict[str, dict[str, Any]] = {}

    n_is_trials = 0
    comp_scale = 1.0
    initial_eq = bt_config.risk.initial_equity_usd

    is_start_idx = 0
    is_end_idx = is_bars
    fold_idx = 0

    while is_end_idx + oos_bars <= len(dev_ts):
        is_t0 = dev_ts[is_start_idx]
        is_t1 = dev_ts[is_end_idx - 1]
        oos_t0 = dev_ts[is_end_idx]
        oos_t1 = dev_ts[is_end_idx + oos_bars - 1]

        best_p = param_combos[0]
        best_score = -float("inf")
        if len(param_combos) == 1:
            # Fixed baseline/benchmark: no IS search needed, still record 1 trial
            best_p = param_combos[0]
            best_score = 0.0
        else:
            for p in param_combos:
                res_is = run_warmup_window(
                    engine=engine,
                    data=data,
                    strategy=strategy_builder(p),
                    window_start_ts=is_t0,
                    window_end_ts=is_t1,
                    warmup_bars=warmup_bars,
                    run_id=f"wf{fold_idx}_is_{n_is_trials}",
                    call_during_warmup=call_during_warmup,
                )
                n_is_trials += 1
                if ledger is not None:
                    ledger.record(
                        res_is, split="in_sample", bars_per_year=bt_config.bars_per_year
                    )
                score = float(res_is.metrics.get(selection_metric, -float("inf")))
                # Prefer configs that actually traded if all else equal
                if res_is.metrics.get("trade_count", 0) == 0:
                    score = -1e9
                if math.isfinite(score) and score > best_score:
                    best_score = score
                    best_p = p

        pkey = json.dumps(best_p, sort_keys=True)
        param_counts[pkey] = param_counts.get(pkey, 0) + 1
        param_lookup[pkey] = best_p

        res_oos = run_warmup_window(
            engine=engine,
            data=data,
            strategy=strategy_builder(best_p),
            window_start_ts=oos_t0,
            window_end_ts=oos_t1,
            warmup_bars=warmup_bars,
            run_id=f"wf{fold_idx}_oos",
            call_during_warmup=call_during_warmup,
        )
        if ledger is not None:
            ledger.record(res_oos, split="oos", bars_per_year=bt_config.bars_per_year)

        # Stitch compounded equity curve across OOS folds
        fold_rets = equity_returns(res_oos.equity_curve)
        stitched_rets.extend(fold_rets.tolist())
        for pt in res_oos.equity_curve:
            stitched_eq.append(
                EquityPoint(
                    ts=pt.ts,
                    balance_usd=pt.balance_usd * comp_scale,
                    equity_usd=pt.equity_usd * comp_scale,
                    open_positions=pt.open_positions,
                    open_risk_usd=pt.open_risk_usd * comp_scale,
                    daily_dd_pct=pt.daily_dd_pct,
                    halted=pt.halted,
                )
            )
        if res_oos.equity_curve:
            comp_scale *= res_oos.equity_curve[-1].equity_usd / initial_eq

        stitched_trades.extend(res_oos.trades)
        stitched_skipped.extend(res_oos.skipped)

        folds_meta.append(
            {
                "fold_idx": fold_idx,
                "is_start": is_t0.isoformat(),
                "is_end": is_t1.isoformat(),
                "oos_start": oos_t0.isoformat(),
                "oos_end": oos_t1.isoformat(),
                "selected_params": best_p,
                "is_sharpe": round(float(best_score), 4)
                if math.isfinite(best_score)
                else None,
                "oos_sharpe": round(float(res_oos.metrics["sharpe"]), 4),
                "oos_return_pct": round(
                    100.0 * float(res_oos.metrics["total_return"]), 3
                ),
                "oos_max_dd_pct": round(
                    100.0 * float(res_oos.metrics["max_drawdown"]), 3
                ),
                "oos_trades": int(res_oos.metrics["trade_count"]),
                "oos_skipped": int(res_oos.metrics["skipped_total"]),
            }
        )

        fold_idx += 1
        is_start_idx += step_bars
        is_end_idx += step_bars

    stitched_metrics = compute_metrics(
        equity_curve=stitched_eq,
        trades=stitched_trades,
        skipped=stitched_skipped,
        initial_equity=initial_eq,
        bars_per_year=bt_config.bars_per_year,
    )
    # Add CVaR 95%
    arr_r = np.asarray(stitched_rets, dtype=np.float64)
    stitched_metrics["cvar_95"] = compute_cvar(arr_r, 0.05)

    most_sel_key = (
        max(param_counts, key=lambda k: param_counts[k]) if param_counts else None
    )
    most_sel = (
        param_lookup[most_sel_key] if most_sel_key is not None else param_combos[0]
    )

    return StitchedWFResult(
        folds=folds_meta,
        oos_equity_curve=stitched_eq,
        oos_returns=arr_r,
        oos_trades=stitched_trades,
        oos_skipped=stitched_skipped,
        stitched_metrics=stitched_metrics,
        n_is_trials=n_is_trials,
        holdout_bars_excluded=holdout_excluded,
        most_selected_params=most_sel,
    )


def run_warmup_holdout(
    *,
    data: dict[str, pd.DataFrame],
    profile: BrokerProfile,
    bt_config: BacktestConfig,
    strategy: Strategy,
    warmup_bars: int,
    run_id: str,
    ledger: TrialsLedger | None = None,
    call_during_warmup: bool = False,
) -> BacktestResult:
    """One-shot evaluation on locked holdout (2025-01-01 -> end) with causal pre-2025 warmup."""
    all_ts = sorted(
        set().union(*(pd.DatetimeIndex(df["ts"]).tolist() for df in data.values()))
    )
    ho_ts = [t for t in all_ts if t >= HOLDOUT_START_TS]
    if not ho_ts:
        raise ValueError("No holdout bars >= 2025-01-01 found in data")
    engine = BacktestEngine(profile=profile, config=bt_config)
    res = run_warmup_window(
        engine=engine,
        data=data,
        strategy=strategy,
        window_start_ts=ho_ts[0],
        window_end_ts=ho_ts[-1],
        warmup_bars=warmup_bars,
        run_id=run_id,
        call_during_warmup=call_during_warmup,
    )
    res.metrics["cvar_95"] = compute_cvar(equity_returns(res.equity_curve), 0.05)
    if ledger is not None:
        ledger.record(res, split="holdout", bars_per_year=bt_config.bars_per_year)
    return res


def compute_cvar(returns: np.ndarray, alpha: float = 0.05) -> float:
    if len(returns) == 0:
        return 0.0
    q = float(np.quantile(returns, alpha))
    tail = returns[returns <= q]
    return float(np.mean(tail)) if len(tail) > 0 else q


def summarize_metrics(m: dict[str, Any]) -> dict[str, Any]:
    return {
        "final_equity_usd": round(float(m.get("final_equity_usd", 500.0)), 2),
        "total_return_pct": round(100.0 * float(m.get("total_return", 0.0)), 2),
        "cagr_pct": round(100.0 * float(m.get("cagr", 0.0)), 2),
        "sharpe": round(float(m.get("sharpe", 0.0)), 3),
        "sortino": round(float(m.get("sortino", 0.0)), 3),
        "calmar": round(float(m.get("calmar", 0.0)), 3),
        "max_dd_pct": round(100.0 * float(m.get("max_drawdown", 0.0)), 2),
        "profit_factor": round(float(m.get("profit_factor", 0.0)), 3),
        "expectancy_usd": round(float(m.get("expectancy_usd", 0.0)), 3),
        "win_rate_pct": round(100.0 * float(m.get("win_rate", 0.0)), 2),
        "trades": int(m.get("trade_count", 0)),
        "turnover_lots": round(float(m.get("turnover_lots", 0.0)), 2),
        "exposure_pct": round(100.0 * float(m.get("exposure_pct", 0.0)), 2),
        "skewness": round(float(m.get("skewness", 0.0)), 3),
        "cvar_95_pct": round(100.0 * float(m.get("cvar_95", 0.0)), 4),
        "total_costs_usd": round(float(m.get("total_costs_usd", 0.0)), 2),
        "total_swap_usd": round(float(m.get("total_swap_usd", 0.0)), 2),
        "skipped_total": int(m.get("skipped_total", 0)),
        "skipped_by_reason": m.get("skipped_by_reason", {}),
    }


def compute_stat_tests(
    *,
    cand_rets: np.ndarray,
    cand_trades: list[Any],
    cand_metrics: dict[str, Any],
    bench_rets_map: dict[str, np.ndarray],
    n_trials: int,
    bars_per_year: float,
    seed: int = 42,
) -> dict[str, Any]:
    mc = monte_carlo_trade_resampling(
        cand_trades, initial_equity=500.0, n_iter=1000, seed=seed
    )
    ci = bootstrap_sharpe_ci(
        cand_rets, bars_per_year=bars_per_year, n_boot=1000, seed=seed
    )
    dsr = deflated_sharpe_ratio(
        observed_sr=float(cand_metrics.get("sharpe", 0.0)),
        n_trials=max(1, n_trials),
        n_obs=max(2, len(cand_rets)),
        skew=float(cand_metrics.get("skewness", 0.0)),
        excess_kurtosis=float(cand_metrics.get("excess_kurtosis", 0.0)),
        annualized=True,
        bars_per_year=bars_per_year,
    )
    vs_bench: dict[str, Any] = {}
    for bname, brets in bench_rets_map.items():
        n_common = min(len(cand_rets), len(brets))
        if n_common < 20:
            continue
        rc = whites_reality_check(
            cand_rets[:n_common],
            brets[:n_common],
            n_boot=500,
            avg_block_len=10.0,
            seed=seed,
        )
        spa = hansens_spa_test(
            cand_rets[:n_common],
            brets[:n_common],
            n_boot=500,
            avg_block_len=10.0,
            seed=seed,
        )
        vs_bench[bname] = {
            "white_rc_p": round(float(rc.p_value), 4),
            "hansen_spa_p_consistent": round(float(spa.p_consistent), 4),
            "hansen_spa_p_lower": round(float(spa.p_lower), 4),
        }

    return {
        "n_trials_for_dsr": int(max(1, n_trials)),
        "dsr": round(float(dsr.dsr), 4),
        "dsr_expected_max_sr": round(float(dsr.expected_max_sr), 4),
        "mc_max_dd_p95_pct": round(100.0 * float(mc.max_dd_p95), 2),
        "mc_max_dd_p50_pct": round(100.0 * float(mc.max_dd_p50), 2),
        "mc_final_eq_p05_usd": round(float(mc.final_equity_p5), 2),
        "sharpe_95ci": [round(float(ci.ci_low), 3), round(float(ci.ci_high), 3)],
        "vs_benchmarks": vs_bench,
    }
