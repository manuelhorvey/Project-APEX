"""Shared data loading, cost config, metrics, regime diagnostics, and walk-forward helpers for APEX-G3B-NRG."""

from __future__ import annotations

import json
import math
import os
from collections import Counter
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Callable

import numpy as np
import pandas as pd
from apexbt import (
    BacktestConfig,
    BacktestEngine,
    BacktestResult,
    BrokerProfile,
    BuyAndHoldStrategy,
    CostConfig,
    FlatCashStrategy,
    ResearchOverrides,
    RiskConfig,
    Strategy,
    SwapRateConfig,
    T01TSMOMStrategy,
    T03HistoricalMeanStrategy,
    TrialsLedger,
    ValidationConfig,
    VolOverlayConfig,
    bootstrap_sharpe_ci,
    deflated_sharpe_ratio,
    equity_returns,
    hansens_spa_test,
    load_profile,
    monte_carlo_trade_resampling,
    run_walk_forward,
    verify_no_lookahead,
    whites_reality_check,
)
from apexbt.data import normalize_timestamps_utc_ns
from apexbt.metrics import compute_metrics

HERE = Path(__file__).resolve().parent
RESULTS_DIR = HERE / "results"
RESULTS_DIR.mkdir(parents=True, exist_ok=True)

DATA_ROOT = Path(
    os.environ.get(
        "APEX_DATA_ROOT",
        Path(__file__).resolve().parents[3] / "research" / "gate3" / "data",
    )
)
PROFILES_DIR = Path(
    os.environ.get(
        "APEX_PROFILES_DIR",
        Path(__file__).resolve().parents[3] / "research" / "brokers" / "profiles",
    )
)

HOLDOUT_START_STR = "2025-01-01T00:00:00Z"
HOLDOUT_START_TS = pd.Timestamp(HOLDOUT_START_STR)
WTI_GAP_CUTOFF_TS = pd.Timestamp("2023-12-01T00:00:00Z")
WTI_POST_GAP_TS = pd.Timestamp("2026-06-29T00:00:00Z")

OVERRIDES = ResearchOverrides(volume_step_fallback=0.01)

BARS_PER_YEAR: dict[str, float] = {
    "D1": 252.0,
    "H4": 1512.0,
    "H1": 6048.0,
    "M15": 24192.0,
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


def build_bt_config(
    symbol: str,
    timeframe: str,
    spread_stress_mult: float = 1.0,
) -> BacktestConfig:
    swaps = {
        symbol: SwapRateConfig(
            mode="rate_diff",
            base_rate_annual=0.0,
            quote_rate_annual=0.0,
            broker_markup_annual=0.015,  # 1.5% p.a. symmetric retail financing drag
        )
    }
    return BacktestConfig(
        timeframe=timeframe,
        bars_per_year=BARS_PER_YEAR[timeframe],
        risk=RiskConfig(initial_equity_usd=500.0),
        costs=CostConfig(
            spread_stress_mult=spread_stress_mult,
            swaps=swaps,
        ),
        vol_overlay=VolOverlayConfig(enabled=False),
        overrides=OVERRIDES,
    )


def _clean_ohlc(df: pd.DataFrame) -> pd.DataFrame:
    out = df.copy()
    out["ts"] = normalize_timestamps_utc_ns(out["ts"])
    out = (
        out.sort_values("ts")
        .drop_duplicates(subset=["ts"], keep="last")
        .reset_index(drop=True)
    )
    # Repair rare Yahoo OHLC envelope violations causally per bar (never across bars)
    out["high"] = np.maximum(out["high"], np.maximum(out["open"], out["close"]))
    out["low"] = np.minimum(out["low"], np.minimum(out["open"], out["close"]))
    if "volume" not in out.columns:
        out["volume"] = 0.0
    if "spread" not in out.columns:
        out["spread"] = np.nan
    return out[["ts", "open", "high", "low", "close", "volume", "spread"]]


def load_energy_series(symbol: str, timeframe: str, split: str = "dev") -> pd.DataFrame:
    """Load strictly non-stitched energy OHLC series.

    split:
      - 'dev': Development period only (< 2025-01-01; for WTI HistData, < 2023-12-01 before gap).
      - 'holdout_full': Full data with warmup for holdout evaluation (>= 2025-01-01).
        For WTI D1/H4/H1, uses Yahoo CL=F (warmed up 2024-08..2024-12); for WTI M15, HistData tail.
      - 'holdout_histdata_tail': WTI canonical HistData post-gap tail (2026-06-29..2026-11-13).
    """
    if symbol == "BRENT":
        path = (
            DATA_ROOT / "parquet" / "histdata" / "BRENT" / f"BRENT_{timeframe}.parquet"
        )
        df = _clean_ohlc(pd.read_parquet(path))
        if split == "dev":
            if timeframe == "H1":
                df = df[df["ts"] >= pd.Timestamp("2016-01-01T00:00:00Z")]
            elif timeframe == "M15":
                df = df[df["ts"] >= pd.Timestamp("2021-01-01T00:00:00Z")]
            return df[df["ts"] < HOLDOUT_START_TS].reset_index(drop=True)
        else:
            # Include 1 year of pre-2025 warmup
            warm_start = (
                pd.Timestamp("2023-06-01T00:00:00Z")
                if timeframe in ("D1", "H4")
                else pd.Timestamp("2024-06-01T00:00:00Z")
            )
            return df[df["ts"] >= warm_start].reset_index(drop=True)

    if symbol == "WTI":
        if split == "dev":
            path = (
                DATA_ROOT / "parquet" / "histdata" / "WTI" / f"WTI_{timeframe}.parquet"
            )
            df = _clean_ohlc(pd.read_parquet(path))
            if timeframe == "H1":
                df = df[df["ts"] >= pd.Timestamp("2016-01-01T00:00:00Z")]
            elif timeframe == "M15":
                df = df[df["ts"] >= pd.Timestamp("2021-01-01T00:00:00Z")]
            return df[df["ts"] < WTI_GAP_CUTOFF_TS].reset_index(drop=True)
        elif split == "holdout_full":
            if timeframe == "D1":
                path = DATA_ROOT / "parquet" / "yahoo" / "WTI" / "WTI_D1.parquet"
                df = _clean_ohlc(pd.read_parquet(path))
                return df[df["ts"] >= pd.Timestamp("2023-06-01T00:00:00Z")].reset_index(
                    drop=True
                )
            elif timeframe in ("H4", "H1"):
                path = (
                    DATA_ROOT
                    / "parquet"
                    / "yahoo_intraday"
                    / "WTI"
                    / f"WTI_FUT_{timeframe}.parquet"
                )
                df = _clean_ohlc(pd.read_parquet(path))
                return df.reset_index(
                    drop=True
                )  # starts 2024-08-04 (5m warmup before 2025-01-01)
            else:  # M15: HistData post-gap tail only
                path = DATA_ROOT / "parquet" / "histdata" / "WTI" / "WTI_M15.parquet"
                df = _clean_ohlc(pd.read_parquet(path))
                return df[df["ts"] >= WTI_POST_GAP_TS].reset_index(drop=True)
        elif split == "holdout_histdata_tail":
            path = (
                DATA_ROOT / "parquet" / "histdata" / "WTI" / f"WTI_{timeframe}.parquet"
            )
            df = _clean_ohlc(pd.read_parquet(path))
            return df[df["ts"] >= WTI_POST_GAP_TS].reset_index(drop=True)

    if symbol == "NATGAS":
        if timeframe != "D1":
            raise ValueError("NATGAS only has D1 data")
        path = DATA_ROOT / "parquet" / "yahoo" / "NATGAS" / "NATGAS_D1.parquet"
        df = _clean_ohlc(pd.read_parquet(path))
        if split == "dev":
            return df[
                (df["ts"] >= pd.Timestamp("2009-01-01T00:00:00Z"))
                & (df["ts"] < HOLDOUT_START_TS)
            ].reset_index(drop=True)
        else:
            return df[df["ts"] >= pd.Timestamp("2023-06-01T00:00:00Z")].reset_index(
                drop=True
            )

    raise ValueError(f"Unknown symbol/split: {symbol}/{timeframe}/{split}")


def wf_config_for(timeframe: str, holdout_start: str | None = None) -> ValidationConfig:
    if timeframe == "D1":
        return ValidationConfig(
            holdout_start_utc=holdout_start,
            wf_mode="rolling",
            is_bars=504,
            oos_bars=252,
            step_bars=252,
            warmup_bars=260,
        )
    if timeframe == "H4":
        return ValidationConfig(
            holdout_start_utc=holdout_start,
            wf_mode="rolling",
            is_bars=3024,
            oos_bars=1512,
            step_bars=1512,
            warmup_bars=1520,
        )
    if timeframe == "H1":
        return ValidationConfig(
            holdout_start_utc=holdout_start,
            wf_mode="rolling",
            is_bars=6048,
            oos_bars=3024,
            step_bars=3024,
            warmup_bars=600,
        )
    # M15
    return ValidationConfig(
        holdout_start_utc=holdout_start,
        wf_mode="rolling",
        is_bars=12096,
        oos_bars=6048,
        step_bars=6048,
        warmup_bars=600,
    )


def rolling_calendar_drawdowns(equity_curve: list[Any]) -> dict[str, float]:
    """Compute max rolling 5-calendar-day and 20-calendar-day equity drawdowns (as negative fractions)."""
    if len(equity_curve) < 2:
        return {"max_dd_5d": 0.0, "max_dd_20d": 0.0}
    ts = pd.to_datetime([p.ts for p in equity_curve], utc=True)
    eq = pd.Series([float(p.equity_usd) for p in equity_curve], index=ts).sort_index()
    # Daily end-of-day equity series
    daily = eq.resample("1D").last().ffill().dropna()
    if len(daily) < 2:
        return {"max_dd_5d": 0.0, "max_dd_20d": 0.0}
    peak5 = daily.rolling(5, min_periods=1).max()
    dd5 = (daily / peak5 - 1.0).min()
    peak20 = daily.rolling(20, min_periods=1).max()
    dd20 = (daily / peak20 - 1.0).min()
    return {
        "max_dd_5d": float(dd5) if math.isfinite(dd5) else 0.0,
        "max_dd_20d": float(dd20) if math.isfinite(dd20) else 0.0,
    }


def stitch_oos_results(
    folds: list[Any], bars_per_year: float
) -> tuple[dict[str, Any], np.ndarray, list[Any]]:
    """Stitch fold OOS equity curves into one continuous compounded OOS curve & compute full metrics."""
    if not folds:
        return (
            {"sharpe": 0.0, "total_return": 0.0, "max_drawdown": 0.0, "trade_count": 0},
            np.array([]),
            [],
        )
    stitched_rets: list[np.ndarray] = []
    stitched_eq_pts: list[Any] = []
    all_trades: list[Any] = []
    skip_counts: Counter[str] = Counter()
    scale = 1.0

    for f in folds:
        res: BacktestResult = f.oos_result
        all_trades.extend(res.trades)
        for sk in res.skipped:
            skip_counts[str(sk.reason)] += 1
        eq = res.equity_curve
        if len(eq) >= 2:
            r = equity_returns(eq)
            stitched_rets.append(r)
            base0 = float(eq[0].equity_usd) if float(eq[0].equity_usd) > 0 else 500.0
            for pt in eq:
                # Re-scale fold equity continuously
                scaled_val = 500.0 * scale * (float(pt.equity_usd) / base0)
                stitched_eq_pts.append(
                    type(pt)(
                        ts=pt.ts,
                        balance_usd=scaled_val,
                        equity_usd=scaled_val,
                        open_positions=pt.open_positions,
                        open_risk_usd=pt.open_risk_usd,
                        daily_dd_pct=pt.daily_dd_pct,
                        halted=pt.halted,
                    )
                )
            scale *= float(eq[-1].equity_usd) / base0

    rets = (
        np.concatenate(stitched_rets)
        if stitched_rets
        else np.array([], dtype=np.float64)
    )
    n_obs = len(rets)
    if n_obs >= 5 and float(np.std(rets, ddof=1)) > 1e-12:
        sr_bar = float(np.mean(rets) / np.std(rets, ddof=1))
        sr_ann = sr_bar * math.sqrt(bars_per_year)
        skew = float(pd.Series(rets).skew())
        kurt = float(pd.Series(rets).kurt())
    else:
        sr_bar = 0.0
        sr_ann = 0.0
        skew = 0.0
        kurt = 0.0

    total_ret = float(scale - 1.0)
    years = max(n_obs / bars_per_year, 1e-6)
    cagr = float((scale ** (1.0 / years)) - 1.0) if scale > 0 else -1.0

    if stitched_eq_pts:
        vals = np.array([p.equity_usd for p in stitched_eq_pts], dtype=np.float64)
        peaks = np.maximum.accumulate(vals)
        max_dd = float(np.min(vals / peaks - 1.0))
        roll_dd = rolling_calendar_drawdowns(stitched_eq_pts)
    else:
        max_dd = 0.0
        roll_dd = {"max_dd_5d": 0.0, "max_dd_20d": 0.0}

    pnls = [float(t.net_pnl_usd) for t in all_trades]
    wins = [p for p in pnls if p > 0]
    losses = [p for p in pnls if p < 0]
    gross_win = sum(wins)
    gross_loss = abs(sum(losses))
    pf = (
        float(gross_win / gross_loss)
        if gross_loss > 1e-12
        else (99.0 if gross_win > 0 else 0.0)
    )
    wr = float(len(wins) / len(pnls)) if pnls else 0.0

    metrics = {
        "sharpe": round(sr_ann, 4),
        "sharpe_per_bar": round(sr_bar, 6),
        "n_obs": n_obs,
        "skewness": round(skew if math.isfinite(skew) else 0.0, 4),
        "excess_kurtosis": round(kurt if math.isfinite(kurt) else 0.0, 4),
        "total_return": round(total_ret, 4),
        "cagr": round(cagr, 4),
        "max_drawdown": round(max_dd, 4),
        "max_dd_5d": round(roll_dd["max_dd_5d"], 4),
        "max_dd_20d": round(roll_dd["max_dd_20d"], 4),
        "trade_count": len(all_trades),
        "win_rate": round(wr, 4),
        "profit_factor": round(pf, 4),
        "total_net_pnl_usd": round(sum(pnls), 2),
        "skipped_total": int(sum(skip_counts.values())),
        "skipped_by_reason": dict(skip_counts),
        "n_folds": len(folds),
    }
    return metrics, rets, all_trades


def causal_regime_breakdown(df: pd.DataFrame, trades: list[Any]) -> dict[str, Any]:
    """Classify each trade entry causally into (trend vs range) x (high_vol vs low_vol).

    Uses only bars strictly <= entry_ts:
      - Efficiency ratio (ER20) = |close - close[-20]| / sum(|diff(close)|, 20); ER >= 0.30 -> 'trend' else 'range'
      - Volatility = ATR14 / close vs rolling 126-bar median of ATR14 / close; >= median -> 'high_vol' else 'low_vol'
    """
    if not trades or len(df) < 150:
        return {}
    work = df[["ts", "high", "low", "close"]].copy()
    tr = np.maximum(
        work["high"] - work["low"],
        np.maximum(
            (work["high"] - work["close"].shift(1)).abs(),
            (work["low"] - work["close"].shift(1)).abs(),
        ),
    )
    atr_pct = tr.rolling(14).mean() / work["close"]
    atr_med = atr_pct.rolling(126, min_periods=30).median()
    er = (work["close"] - work["close"].shift(20)).abs() / (
        work["close"].diff().abs().rolling(20).sum().replace(0, np.nan)
    )
    work["trend_lbl"] = np.where(er >= 0.30, "trend", "range")
    work["vol_lbl"] = np.where(atr_pct >= atr_med, "high_vol", "low_vol")
    work = work.set_index("ts")

    buckets: dict[str, list[float]] = {
        "trend_high_vol": [],
        "trend_low_vol": [],
        "range_high_vol": [],
        "range_low_vol": [],
    }
    idx = work.index
    for t in trades:
        ets = pd.Timestamp(t.entry_ts)
        if ets.tzinfo is None:
            ets = ets.tz_localize("UTC")
        pos = idx.searchsorted(ets, side="right") - 1
        if pos < 0:
            continue
        row = work.iloc[pos]
        key = f"{row['trend_lbl']}_{row['vol_lbl']}"
        if key in buckets:
            buckets[key].append(float(t.net_pnl_usd))

    out: dict[str, Any] = {}
    for k, pnls in buckets.items():
        if not pnls:
            out[k] = {
                "trades": 0,
                "net_pnl_usd": 0.0,
                "win_rate": 0.0,
                "avg_pnl_usd": 0.0,
            }
        else:
            out[k] = {
                "trades": len(pnls),
                "net_pnl_usd": round(sum(pnls), 2),
                "win_rate": round(sum(1 for p in pnls if p > 0) / len(pnls), 4),
                "avg_pnl_usd": round(float(np.mean(pnls)), 3),
            }
    return out


class WarmupGate(Strategy):
    """Suppress signals before active_from while letting inner strategy warm up causally."""

    def __init__(self, inner: Strategy, active_from: datetime) -> None:
        self.inner = inner
        self.name = inner.name
        self.active_from = active_from

    def params(self) -> dict[str, Any]:
        return self.inner.params()

    def generate_signals(self, ts: datetime, history: dict[str, Any]) -> list[Any]:
        sigs = self.inner.generate_signals(ts, history)
        if ts < self.active_from:
            return []
        return sigs
