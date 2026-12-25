"""Data loader, spread sidecar merger, swap builder, and extra diagnostics for Gate 3B FX Majors."""

from __future__ import annotations

import os

import math
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

from apexbt.broker import BrokerProfile, load_profile
from apexbt.config import (
    BacktestConfig,
    CostConfig,
    ResearchOverrides,
    RiskConfig,
    SwapRateConfig,
)
from apexbt.data import load_ohlc_parquet
from apexbt.types import BacktestResult, EquityPoint

DATA_ROOT = Path(
    os.environ.get(
        "APEX_DATA_ROOT",
        Path(__file__).resolve().parents[4] / "research" / "gate3" / "data",
    )
)
PROFILES_DIR = Path(
    os.environ.get(
        "APEX_PROFILES_DIR",
        Path(__file__).resolve().parents[4] / "research" / "brokers" / "profiles",
    )
)

MAJORS: list[str] = [
    "EURUSD",
    "GBPUSD",
    "USDJPY",
    "USDCHF",
    "AUDUSD",
    "NZDUSD",
    "USDCAD",
]

BARS_PER_YEAR: dict[str, float] = {
    "D1": 252.0,
    "H4": 252.0 * 6.0,
    "H1": 252.0 * 24.0,
    "M15": 252.0 * 96.0,
}

# Conservative retail spread floor (same as apexbt CostConfig.default_spread_price_units)
RETAIL_SPREAD_FLOOR: dict[str, float] = {
    "EURUSD": 0.00010,
    "GBPUSD": 0.00012,
    "USDJPY": 0.012,
    "USDCHF": 0.00015,
    "AUDUSD": 0.00012,
    "NZDUSD": 0.00018,
    "USDCAD": 0.00015,
}

# Dev-period (2015-2024) mean 3M interbank rates from CARRY_3M_DIFF.parquet (causal, dev-only)
DEV_SWAP_RATES: dict[str, tuple[float, float]] = {
    "EURUSD": (0.005143, 0.019642),
    "GBPUSD": (0.015375, 0.019642),
    "USDJPY": (0.019642, 0.000472),
    "USDCHF": (0.019642, -0.002739),
    "AUDUSD": (0.019717, 0.019642),
    "NZDUSD": (0.025645, 0.019642),
    "USDCAD": (0.019642, 0.016700),
}

# Fallback FX rates to USD for non-USD-quoted pairs (USDJPY, USDCHF, USDCAD)
FX_FALLBACK: dict[str, float] = {
    "USDJPY": 135.0,
    "USDCHF": 0.90,
    "USDCAD": 1.35,
}


def load_exness_profiles() -> dict[str, BrokerProfile]:
    ov = ResearchOverrides(volume_step_fallback=0.01)
    return {
        "exness-standard": load_profile(
            PROFILES_DIR / "exness-standard.json", overrides=ov
        ),
        "exness-standard-cent": load_profile(
            PROFILES_DIR / "exness-standard-cent.json", overrides=ov
        ),
    }


def make_backtest_config(
    symbol: str,
    timeframe: str,
    spread_stress_mult: float = 1.0,
) -> BacktestConfig:
    base_r, quote_r = DEV_SWAP_RATES[symbol]
    swaps = {
        symbol: SwapRateConfig(
            mode="rate_diff",
            base_rate_annual=base_r,
            quote_rate_annual=quote_r,
            broker_markup_annual=0.015,
        )
    }
    costs = CostConfig(
        spread_stress_mult=spread_stress_mult,
        default_slippage_spread_frac=0.15,
        swaps=swaps,
    )
    risk = RiskConfig(
        initial_equity_usd=500.0,
        risk_per_trade_pct=0.01,
        min_reward_to_risk=2.5,
        max_concurrent_positions=4,
        max_aggregate_open_risk_pct=0.02,
        daily_dd_halt_pct=0.025,
    )
    ov = ResearchOverrides(volume_step_fallback=0.01)
    return BacktestConfig(
        timeframe=timeframe,
        bars_per_year=BARS_PER_YEAR[timeframe],
        risk=risk,
        costs=costs,
        overrides=ov,
        fx_rates_fallback_to_usd=dict(FX_FALLBACK),
    )


def load_symbol_df(
    symbol: str,
    timeframe: str,
    start_utc: str | None = None,
    end_utc: str | None = None,
) -> pd.DataFrame:
    """Load canonical OHLC Parquet and merge 2015+ tick spread sidecars floored at retail spread."""
    path = DATA_ROOT / "parquet" / "histdata" / symbol / f"{symbol}_{timeframe}.parquet"
    df = load_ohlc_parquet(path)

    # Merge spread sidecar
    floor = RETAIL_SPREAD_FLOOR[symbol]
    if timeframe in ("M15", "H1", "D1"):
        sp_path = (
            DATA_ROOT
            / "parquet"
            / "spreads"
            / symbol
            / f"{symbol}_{timeframe}_spread.parquet"
        )
        if sp_path.exists():
            sp = pd.read_parquet(sp_path)[["ts", "spread_mean"]].copy()
            sp["ts"] = pd.to_datetime(sp["ts"], utc=True)
            df = df.merge(sp, on="ts", how="left")
            df["spread"] = np.where(
                df["spread_mean"].notna(),
                np.maximum(df["spread_mean"].to_numpy(dtype=np.float64), floor),
                floor,
            )
            df = df.drop(columns=["spread_mean"])
        else:
            df["spread"] = floor
    elif timeframe == "H4":
        sp_path = (
            DATA_ROOT / "parquet" / "spreads" / symbol / f"{symbol}_H1_spread.parquet"
        )
        if sp_path.exists():
            sp = pd.read_parquet(sp_path)[["ts", "spread_mean"]].copy()
            sp["ts"] = pd.to_datetime(sp["ts"], utc=True)
            sp["ts_h4"] = sp["ts"].dt.floor("4h")
            sp4 = (
                sp.groupby("ts_h4", as_index=False)["spread_mean"]
                .mean()
                .rename(columns={"ts_h4": "ts"})
            )
            df = df.merge(sp4, on="ts", how="left")
            df["spread"] = np.where(
                df["spread_mean"].notna(),
                np.maximum(df["spread_mean"].to_numpy(dtype=np.float64), floor),
                floor,
            )
            df = df.drop(columns=["spread_mean"])
        else:
            df["spread"] = floor

    if start_utc is not None:
        df = df[df["ts"] >= pd.Timestamp(start_utc, tz="UTC")]
    if end_utc is not None:
        df = df[df["ts"] < pd.Timestamp(end_utc, tz="UTC")]
    return df.reset_index(drop=True)


def load_carry_series() -> dict[str, tuple[np.ndarray, np.ndarray]]:
    """Load causal lagged monthly 3M rate differential (base - quote) per major.
    Shifted by 1 month so bar at month M only sees month M-1 rate differential.
    Returns dict[symbol] -> (ts_ns_sorted, diff_values).
    """
    path = DATA_ROOT / "parquet" / "macro" / "CARRY_3M_DIFF.parquet"
    df = pd.read_parquet(path)
    df["date"] = pd.to_datetime(df["date"], utc=True)
    out: dict[str, tuple[np.ndarray, np.ndarray]] = {}
    for sym in MAJORS:
        sub = df[df["symbol"] == sym].sort_values("date").copy()
        # Lag by 1 month (shift 1) for strict causality
        sub["diff_lag"] = sub["diff_base_minus_quote"].shift(1)
        sub = sub.dropna(subset=["diff_lag"])
        ts_ns = pd.DatetimeIndex(sub["date"]).as_unit("ns").astype("int64").to_numpy()
        vals = sub["diff_lag"].to_numpy(dtype=np.float64)
        out[sym] = (ts_ns, vals)
    return out


def compute_rolling_dd(equity_curve: list[EquityPoint]) -> dict[str, float]:
    """Compute max rolling 5-trading-day and 20-trading-day equity drawdowns."""
    if not equity_curve:
        return {"max_rolling_5d_dd": 0.0, "max_rolling_20d_dd": 0.0}
    ts = pd.DatetimeIndex([p.ts for p in equity_curve])
    eq = pd.Series([p.equity_usd for p in equity_curve], index=ts)
    # Daily last equity (only days with bars)
    daily = eq.resample("1D").last().dropna()
    if len(daily) < 2:
        return {"max_rolling_5d_dd": 0.0, "max_rolling_20d_dd": 0.0}
    dd5 = 0.0
    dd20 = 0.0
    vals = daily.to_numpy(dtype=np.float64)
    for win, label in [(5, "5d"), (20, "20d")]:
        roll_max = pd.Series(vals).rolling(win, min_periods=1).max().to_numpy()
        dds = np.where(roll_max > 0, (roll_max - vals) / roll_max, 0.0)
        m = float(np.max(dds)) if len(dds) else 0.0
        if label == "5d":
            dd5 = m
        else:
            dd20 = m
    return {"max_rolling_5d_dd": dd5, "max_rolling_20d_dd": dd20}


def compute_regime_breakdown(
    df: pd.DataFrame,
    result: BacktestResult,
    bars_per_year: float,
) -> dict[str, dict[str, Any]]:
    """Compute causal 4-quadrant regime breakdown (TREND/RANGE x HIGH_VOL/LOW_VOL).
    Strictly causal: regime at bar t uses only OHLC <= t.
    """
    if len(result.equity_curve) < 5 or len(df) < 100:
        return {}
    close = df["close"].to_numpy(dtype=np.float64)
    high = df["high"].to_numpy(dtype=np.float64)
    low = df["low"].to_numpy(dtype=np.float64)

    # Causal ATR(14)
    prev_c = np.concatenate([[close[0]], close[:-1]])
    tr = np.maximum(high - low, np.maximum(np.abs(high - prev_c), np.abs(low - prev_c)))
    atr14 = pd.Series(tr).rolling(14, min_periods=14).mean().to_numpy()
    ema50 = pd.Series(close).ewm(span=50, adjust=False).mean().to_numpy()
    atr_med100 = pd.Series(atr14).rolling(100, min_periods=50).median().to_numpy()

    trend_flag = np.where(atr14 > 0, (np.abs(close - ema50) / atr14) > 1.5, False)
    highvol_flag = np.where(np.isfinite(atr_med100), atr14 > atr_med100, False)

    ts_to_regime: dict[int, str] = {}
    ts_ns = (
        pd.DatetimeIndex(pd.to_datetime(df["ts"], utc=True))
        .as_unit("ns")
        .astype("int64")
        .to_numpy()
    )
    for i in range(len(df)):
        t_lbl = "TREND" if trend_flag[i] else "RANGE"
        v_lbl = "HIGH_VOL" if highvol_flag[i] else "LOW_VOL"
        ts_to_regime[int(ts_ns[i])] = f"{t_lbl}_{v_lbl}"

    eq = np.array([p.equity_usd for p in result.equity_curve], dtype=np.float64)
    eq_ts = (
        pd.DatetimeIndex([p.ts for p in result.equity_curve])
        .as_unit("ns")
        .astype("int64")
        .to_numpy()
    )
    rets = np.zeros(len(eq), dtype=np.float64)
    rets[1:] = np.where(eq[:-1] > 0, eq[1:] / eq[:-1] - 1.0, 0.0)

    # Assign trades by entry timestamp regime
    trade_pnl_by_reg: dict[str, list[float]] = {
        "TREND_HIGH_VOL": [],
        "TREND_LOW_VOL": [],
        "RANGE_HIGH_VOL": [],
        "RANGE_LOW_VOL": [],
    }
    for tr_obj in result.trades:
        ns = int(pd.Timestamp(tr_obj.entry_ts).as_unit("ns").value)
        reg = ts_to_regime.get(ns)
        if reg in trade_pnl_by_reg:
            trade_pnl_by_reg[reg].append(float(tr_obj.net_pnl_usd))

    out: dict[str, dict[str, Any]] = {}
    for reg in ("TREND_HIGH_VOL", "TREND_LOW_VOL", "RANGE_HIGH_VOL", "RANGE_LOW_VOL"):
        mask = np.array([ts_to_regime.get(int(ns)) == reg for ns in eq_ts], dtype=bool)
        r_sub = rets[mask]
        n_bars = int(np.sum(mask))
        if n_bars > 10 and np.std(r_sub, ddof=1) > 0:
            sr = float(
                np.mean(r_sub) / np.std(r_sub, ddof=1) * math.sqrt(bars_per_year)
            )
        else:
            sr = 0.0
        tp = trade_pnl_by_reg[reg]
        out[reg] = {
            "n_bars": n_bars,
            "sharpe_ann": round(sr, 4),
            "trade_count": len(tp),
            "net_pnl_usd": round(float(sum(tp)), 2),
            "win_rate": round(float(sum(1 for x in tp if x > 0) / len(tp)), 4)
            if tp
            else 0.0,
        }
    return out


def summarize_skips(result: BacktestResult) -> dict[str, int]:
    counts: dict[str, int] = {}
    for sk in result.skipped:
        k = str(sk.reason.value)
        counts[k] = counts.get(k, 0) + 1
    return counts
