"""Shared utilities for Project APEX Gate 3B Metals discovery."""

from __future__ import annotations

import os

import json
import math
from collections.abc import Callable
from dataclasses import asdict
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
    RiskConfig,
    Strategy,
    SwapRateConfig,
    TrialsLedger,
    deflated_sharpe_ratio,
    equity_returns,
    load_profile,
    load_universe,
)
from apexbt.metrics import compute_metrics
from strategies import WarmupGatedStrategy

DATA_ROOT = Path(
    os.environ.get(
        "APEX_DATA_ROOT",
        Path(__file__).resolve().parents[4] / "research" / "gate3" / "data",
    )
)
SPREADS_DIR = DATA_ROOT / "parquet" / "spreads"
PROFILES_DIR = Path(
    os.environ.get(
        "APEX_PROFILES_DIR",
        Path(__file__).resolve().parents[4] / "research" / "brokers" / "profiles",
    )
)
OUT_DIR = Path(__file__).resolve().parent
RESULTS_DIR = OUT_DIR / "results"
PLOTS_DIR = OUT_DIR / "plots"

HOLDOUT_START_STR = "2025-01-01T00:00:00Z"
HOLDOUT_START_TS = pd.Timestamp(HOLDOUT_START_STR)

OVERRIDES = ResearchOverrides(volume_step_fallback=0.01)

BARS_PER_YEAR: dict[str, float] = {
    "D1": 252.0,
    "H4": 1512.0,
    "H1": 6048.0,
    "M15": 24192.0,
}

WF_CONFIGS: dict[str, dict[str, Any]] = {
    "D1": {
        "dev_start": "2009-05-01T00:00:00Z",
        "is_bars": 756,
        "oos_bars": 252,
        "step_bars": 252,
        "warmup_bars": 260,
    },
    "H4": {
        "dev_start": "2009-05-01T00:00:00Z",
        "is_bars": 3024,
        "oos_bars": 1512,
        "step_bars": 1512,
        "warmup_bars": 400,
    },
    "H1": {
        "dev_start": "2015-01-01T00:00:00Z",
        "is_bars": 6048,
        "oos_bars": 3024,
        "step_bars": 3024,
        "warmup_bars": 300,
    },
    "M15": {
        "dev_start": "2020-01-01T00:00:00Z",
        "is_bars": 24192,
        "oos_bars": 12096,
        "step_bars": 12096,
        "warmup_bars": 400,
    },
}

GATE3_FAMILIES = {"T01_TSMOM", "T02_MULTI_TREND", "T09_DONCHIAN", "R09_REVERSION"}


def holdout_label(family_name: str) -> str:
    base = family_name.split("__")[0]
    return "PARTIALLY_CONTAMINATED" if base in GATE3_FAMILIES else "CLEAN"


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
    symbols: list[str], spread_stress_mult: float = 1.0
) -> CostConfig:
    swaps = {
        sym: SwapRateConfig(
            mode="rate_diff",
            base_rate_annual=0.0,
            quote_rate_annual=0.0,
            broker_markup_annual=0.015,
        )
        for sym in symbols
    }
    return CostConfig(spread_stress_mult=spread_stress_mult, swaps=swaps)


def build_engine(
    profile: BrokerProfile,
    timeframe: str,
    symbols: list[str],
    spread_stress_mult: float = 1.0,
) -> BacktestEngine:
    cfg = BacktestConfig(
        timeframe=timeframe,
        bars_per_year=BARS_PER_YEAR[timeframe],
        risk=RiskConfig(),
        costs=build_cost_config(symbols, spread_stress_mult=spread_stress_mult),
        overrides=OVERRIDES,
    )
    return BacktestEngine(profile=profile, config=cfg)


def load_metals_data(
    symbols: list[str],
    timeframe: str,
    start_utc: str | None = None,
) -> dict[str, pd.DataFrame]:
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
        sidecar = SPREADS_DIR / sym / f"{sym}_{timeframe}_spread.parquet"
        if sidecar.exists():
            sp_df = pd.read_parquet(sidecar)[["ts", "spread_median"]]
            sp_df["ts"] = pd.to_datetime(sp_df["ts"], utc=True).astype(
                "datetime64[ns, UTC]"
            )
            merged = df.merge(sp_df, on="ts", how="left")
            base_sp = float(defaults.get(sym, 0.0))
            merged["spread"] = (
                merged["spread_median"]
                .fillna(base_sp)
                .clip(lower=base_sp)
                .astype(np.float64)
            )
            df = merged.drop(columns=["spread_median"])
        out[sym] = df
    return out


def compute_rolling_dd(equity_curve: list[EquityPoint], window_days: int) -> float:
    """Compute max rolling drawdown over calendar window_days from daily resampled equity."""
    if len(equity_curve) < 2:
        return 0.0
    s = pd.Series(
        [pt.equity_usd for pt in equity_curve],
        index=pd.DatetimeIndex([pt.ts for pt in equity_curve], tz="UTC"),
    )
    daily = s.resample("1D").last().dropna()
    if len(daily) < 2:
        return 0.0
    roll_peak = daily.rolling(window=window_days, min_periods=1).max()
    dd = (roll_peak - daily) / roll_peak.replace(0.0, np.nan)
    val = float(dd.max())
    return val if math.isfinite(val) else 0.0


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
        sub_data[sym] = pd.concat([pre, act], ignore_index=True)

    gated = WarmupGatedStrategy(
        inner=strategy,
        active_from_ts=window_start_ts.to_pydatetime(),
        call_during_warmup=call_during_warmup,
    )
    res = engine.run(sub_data, gated, run_id=run_id)
    # Trim equity curve to active window [window_start_ts, window_end_ts]
    start_dt = window_start_ts.to_pydatetime()
    act_eq = [pt for pt in res.equity_curve if pt.ts >= start_dt]
    if act_eq:
        res.equity_curve = act_eq
        res.metrics = compute_metrics(
            equity_curve=res.equity_curve,
            trades=res.trades,
            skipped=res.skipped,
            initial_equity=engine.config.risk.initial_equity_usd,
            bars_per_year=engine.config.bars_per_year,
        )
    return res


def stitch_oos_results(
    fold_results: list[BacktestResult],
    bars_per_year: float,
    initial_equity: float = 500.0,
) -> dict[str, Any]:
    """Chain OOS fold returns multiplicatively into a single continuous OOS equity curve."""
    stitched_eq: list[EquityPoint] = []
    all_trades = []
    all_skipped = []
    scale = 1.0

    for res in fold_results:
        all_trades.extend(res.trades)
        all_skipped.extend(res.skipped)
        if not res.equity_curve:
            continue
        fold_start_eq = res.equity_curve[0].equity_usd
        if fold_start_eq <= 0:
            continue
        for i, pt in enumerate(res.equity_curve):
            if stitched_eq and i == 0 and pt.ts <= stitched_eq[-1].ts:
                continue
            mult = pt.equity_usd / fold_start_eq
            eq_val = initial_equity * scale * mult
            stitched_eq.append(
                EquityPoint(
                    ts=pt.ts,
                    balance_usd=eq_val,
                    equity_usd=eq_val,
                    open_positions=pt.open_positions,
                    open_risk_usd=pt.open_risk_usd,
                    daily_dd_pct=pt.daily_dd_pct,
                    halted=pt.halted,
                )
            )
        scale *= res.equity_curve[-1].equity_usd / fold_start_eq

    m = compute_metrics(
        equity_curve=stitched_eq,
        trades=all_trades,
        skipped=all_skipped,
        initial_equity=initial_equity,
        bars_per_year=bars_per_year,
    )
    m["max_dd_5d"] = compute_rolling_dd(stitched_eq, 5)
    m["max_dd_20d"] = compute_rolling_dd(stitched_eq, 20)
    m["daily_dd_halts"] = sum(1 for pt in stitched_eq if pt.halted)

    rets = equity_returns(stitched_eq)
    m["n_obs"] = int(len(rets))
    if len(rets) > 3 and float(np.std(rets)) > 1e-12:
        s = pd.Series(rets)
        m["skew"] = float(s.skew())
        m["excess_kurtosis"] = float(s.kurt())
    else:
        m["skew"] = 0.0
        m["excess_kurtosis"] = 0.0

    # Skip breakdown
    skip_counts: dict[str, int] = {}
    for sk in all_skipped:
        k = sk.reason.value if hasattr(sk.reason, "value") else str(sk.reason)
        skip_counts[k] = skip_counts.get(k, 0) + 1
    m["skip_breakdown"] = skip_counts
    return {
        "metrics": m,
        "equity_curve": stitched_eq,
        "trades": all_trades,
        "skipped": all_skipped,
    }


def causal_regime_breakdown(
    df: pd.DataFrame,
    equity_curve: list[EquityPoint],
    bars_per_year: float,
) -> dict[str, dict[str, float]]:
    """2x2 strictly causal regime breakdown: (trend/range via ER20) x (high_vol/low_vol via ATR14/close)."""
    if len(equity_curve) < 10 or len(df) < 120:
        return {}
    c = df["close"].to_numpy(dtype=np.float64)
    h = df["high"].to_numpy(dtype=np.float64)
    lo = df["low"].to_numpy(dtype=np.float64)
    ts = pd.to_datetime(df["ts"], utc=True)

    # Causal ER20
    diff1 = np.abs(np.diff(c, prepend=c[0]))
    er_num = np.abs(c - np.roll(c, 20))
    er_den = pd.Series(diff1).rolling(20).sum().to_numpy()
    er = np.where(er_den > 1e-12, er_num / er_den, 0.0)

    # Causal ATR14 / close vs rolling 100-bar median
    prev_c = np.roll(c, 1)
    prev_c[0] = c[0]
    tr = np.maximum(h - lo, np.maximum(np.abs(h - prev_c), np.abs(lo - prev_c)))
    atr14 = pd.Series(tr).rolling(14).mean().to_numpy()
    rel_vol = np.where(c > 0, atr14 / c, 0.0)
    vol_med = pd.Series(rel_vol).rolling(100, min_periods=30).median().to_numpy()

    labels = []
    for i in range(len(c)):
        t_lbl = "trend" if er[i] >= 0.30 else "range"
        v_lbl = (
            "high_vol"
            if (math.isfinite(vol_med[i]) and rel_vol[i] >= vol_med[i])
            else "low_vol"
        )
        labels.append(f"{t_lbl}_{v_lbl}")

    reg_s = pd.Series(labels, index=pd.DatetimeIndex(ts))
    eq_s = pd.Series(
        [pt.equity_usd for pt in equity_curve],
        index=pd.DatetimeIndex([pt.ts for pt in equity_curve], tz="UTC"),
    )
    ret_s = eq_s.pct_change().dropna()
    aligned = reg_s.reindex(ret_s.index, method="ffill").dropna()
    ret_s = ret_s.loc[aligned.index]

    out: dict[str, dict[str, float]] = {}
    for reg in ["trend_high_vol", "trend_low_vol", "range_high_vol", "range_low_vol"]:
        r = ret_s[aligned == reg].to_numpy(dtype=np.float64)
        if len(r) < 5:
            out[reg] = {"bars": int(len(r)), "sharpe": 0.0, "cum_return": 0.0}
            continue
        sd = float(np.std(r, ddof=1))
        sr = float(np.mean(r) / sd * math.sqrt(bars_per_year)) if sd > 1e-12 else 0.0
        cum = float(np.prod(1.0 + r) - 1.0)
        out[reg] = {
            "bars": int(len(r)),
            "sharpe": round(sr, 4),
            "cum_return": round(cum, 4),
        }
    return out


def build_wf_folds(
    df: pd.DataFrame,
    is_bars: int,
    oos_bars: int,
    step_bars: int,
    warmup_bars: int,
) -> list[dict[str, pd.Timestamp]]:
    """Build strictly causal rolling WF folds on dev df (< 2025-01-01)."""
    ts = pd.to_datetime(df["ts"], utc=True)
    n = len(ts)
    folds = []
    start = warmup_bars
    while start + is_bars + oos_bars <= n:
        is_start = ts.iloc[start]
        is_end = ts.iloc[start + is_bars - 1]
        oos_start = ts.iloc[start + is_bars]
        oos_end = ts.iloc[min(n - 1, start + is_bars + oos_bars - 1)]
        folds.append(
            {
                "is_start": is_start,
                "is_end": is_end,
                "oos_start": oos_start,
                "oos_end": oos_end,
            }
        )
        start += step_bars
    # Include final partial OOS fold if >= 25% of oos_bars remains
    if start + is_bars < n and (n - (start + is_bars)) >= max(30, oos_bars // 4):
        folds.append(
            {
                "is_start": ts.iloc[start],
                "is_end": ts.iloc[start + is_bars - 1],
                "oos_start": ts.iloc[start + is_bars],
                "oos_end": ts.iloc[n - 1],
            }
        )
    return folds
