"""Pre-registered Round 2 multi-account walk-forward scalping edge test.

Evaluates:
  - Part A: All 5 Round-1 causal PulseScanner M15 detectors across 9 symbols
    under 4 official Exness account cost models (Standard, Pro, Raw Spread, Zero).
  - Part B: 6 new pre-registered, economically motivated causal M15 detectors
    with wider-target exit geometry (210 new alpha trials; 42,975 cumulative)
    across all 4 Exness account cost models at the $504.31 reference balance.

Strictly causal: signals computed on closed bar t, filled at bar t+1 open,
worst-case SL-before-TP intrabar tie-breaking, 24h fold embargo, rollover
blackout 21:55-22:15 UTC, full spread + slippage + commission accounting.
"""

from __future__ import annotations

import csv
import hashlib
import itertools
import json
import math
import time
from concurrent.futures import ProcessPoolExecutor
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
from research.scalping.run_walkforward import (
    FOLDS,
    M15_UNIVERSE,
    MIN_LOT,
    SLIPPAGE_POINTS_PER_SIDE,
    InstrumentSpec,
    SimTrade,
    compute_cscv_pbo,
    deflated_sharpe_ratio,
    extract_signals,
    load_series,
    summarize_trades,
)
from research.scalping.run_walkforward import PARAM_GRID as R1_PARAM_GRID
from research.scalping.run_walkforward import STRATEGY_KINDS as R1_STRATEGY_KINDS

from apex.domain import Side
from apex.runtime.hygiene import is_rollover_blackout
from apex.scalping.costs import compute_cost_adjusted_expectancy

REPO_ROOT = Path(__file__).resolve().parents[2]
RESULTS_R2_DIR = Path(__file__).resolve().parent / "results_r2"
REGISTRY_PATH = Path(__file__).resolve().parent / "evidence_registry.json"

ACCOUNT_BALANCE_USD = 504.31
RISK_FRACTION = 0.01
MAX_RISK_USD = ACCOUNT_BALANCE_USD * RISK_FRACTION  # $5.0431

PRIOR_CUMULATIVE_TRIALS = 42_765  # 42,000 Gate 3 + 765 Round 1
R1_STUDY_TRIALS = 765

# Modest wider-target exit grid for Part B (all >= 2.5 charter minimum)
R2_STOP_ATR_GRID: tuple[float, ...] = (1.2, 1.6)
R2_TARGET_RR_GRID: tuple[float, ...] = (2.8, 3.5, 4.5)
R2_PARAM_GRID: tuple[tuple[float, float], ...] = tuple(
    itertools.product(R2_STOP_ATR_GRID, R2_TARGET_RR_GRID)
)

ACCOUNT_TYPES: tuple[str, ...] = ("standard", "pro", "raw_spread", "zero")


@dataclass(frozen=True, slots=True)
class AccountSymbolCost:
    """Spread & round-turn commission parameters for one (account_type, symbol)."""

    account_type: str
    symbol: str
    typical_spread_points: float
    commission_rt_usd: float
    spread_basis: str
    commission_source: str


# Official Exness cost schedule per PREREGISTRATION_R2.md (retrieved 2026-12-31)
EXNESS_COST_TABLE: dict[str, dict[str, AccountSymbolCost]] = {
    "standard": {
        "EURUSD": AccountSymbolCost(
            "standard",
            "EURUSD",
            8.0,
            0.0,
            "stated_typical_scaled_from_pro",
            "official_exness_commission_free",
        ),
        "GBPUSD": AccountSymbolCost(
            "standard",
            "GBPUSD",
            10.0,
            0.0,
            "stated_typical_scaled_from_pro",
            "official_exness_commission_free",
        ),
        "USDCHF": AccountSymbolCost(
            "standard",
            "USDCHF",
            12.0,
            0.0,
            "stated_typical_scaled_from_pro",
            "official_exness_commission_free",
        ),
        "USDJPY": AccountSymbolCost(
            "standard",
            "USDJPY",
            11.0,
            0.0,
            "stated_typical_scaled_from_pro",
            "official_exness_commission_free",
        ),
        "AUDUSD": AccountSymbolCost(
            "standard",
            "AUDUSD",
            12.0,
            0.0,
            "stated_typical_scaled_from_pro",
            "official_exness_commission_free",
        ),
        "NZDUSD": AccountSymbolCost(
            "standard",
            "NZDUSD",
            15.0,
            0.0,
            "stated_typical_scaled_from_pro",
            "official_exness_commission_free",
        ),
        "USDCAD": AccountSymbolCost(
            "standard",
            "USDCAD",
            12.0,
            0.0,
            "stated_typical_scaled_from_pro",
            "official_exness_commission_free",
        ),
        "XAUUSD": AccountSymbolCost(
            "standard",
            "XAUUSD",
            200.0,
            0.0,
            "stated_typical_scaled_from_pro",
            "official_exness_commission_free",
        ),
        "BTCUSD": AccountSymbolCost(
            "standard",
            "BTCUSD",
            1800.0,
            0.0,
            "stated_typical_scaled_from_pro",
            "official_exness_commission_free",
        ),
    },
    "pro": {
        "EURUSD": AccountSymbolCost(
            "pro",
            "EURUSD",
            6.0,
            0.0,
            "recorded_exness_pro_bar_spread",
            "official_exness_commission_free",
        ),
        "GBPUSD": AccountSymbolCost(
            "pro",
            "GBPUSD",
            7.0,
            0.0,
            "recorded_exness_pro_bar_spread",
            "official_exness_commission_free",
        ),
        "USDCHF": AccountSymbolCost(
            "pro",
            "USDCHF",
            8.0,
            0.0,
            "recorded_exness_pro_bar_spread",
            "official_exness_commission_free",
        ),
        "USDJPY": AccountSymbolCost(
            "pro",
            "USDJPY",
            6.0,
            0.0,
            "recorded_exness_pro_bar_spread",
            "official_exness_commission_free",
        ),
        "AUDUSD": AccountSymbolCost(
            "pro",
            "AUDUSD",
            7.0,
            0.0,
            "gate3_spread_floored_exness_pro",
            "official_exness_commission_free",
        ),
        "NZDUSD": AccountSymbolCost(
            "pro",
            "NZDUSD",
            9.0,
            0.0,
            "gate3_spread_floored_exness_pro",
            "official_exness_commission_free",
        ),
        "USDCAD": AccountSymbolCost(
            "pro",
            "USDCAD",
            8.0,
            0.0,
            "gate3_spread_floored_exness_pro",
            "official_exness_commission_free",
        ),
        "XAUUSD": AccountSymbolCost(
            "pro",
            "XAUUSD",
            125.0,
            0.0,
            "recorded_exness_pro_h4_median",
            "official_exness_commission_free",
        ),
        "BTCUSD": AccountSymbolCost(
            "pro",
            "BTCUSD",
            1260.0,
            0.0,
            "recorded_exness_pro_h1_median",
            "official_exness_commission_free",
        ),
    },
    "raw_spread": {
        "EURUSD": AccountSymbolCost(
            "raw_spread",
            "EURUSD",
            1.0,
            7.00,
            "stated_typical_with_pro_widening",
            "official_exness_help_3.50_per_side",
        ),
        "GBPUSD": AccountSymbolCost(
            "raw_spread",
            "GBPUSD",
            1.0,
            7.00,
            "stated_typical_with_pro_widening",
            "official_exness_help_3.50_per_side",
        ),
        "USDCHF": AccountSymbolCost(
            "raw_spread",
            "USDCHF",
            2.0,
            7.00,
            "stated_typical_with_pro_widening",
            "official_exness_help_3.50_per_side",
        ),
        "USDJPY": AccountSymbolCost(
            "raw_spread",
            "USDJPY",
            1.0,
            7.00,
            "stated_typical_with_pro_widening",
            "official_exness_help_3.50_per_side",
        ),
        "AUDUSD": AccountSymbolCost(
            "raw_spread",
            "AUDUSD",
            2.0,
            7.00,
            "stated_typical_with_pro_widening",
            "official_exness_help_3.50_per_side",
        ),
        "NZDUSD": AccountSymbolCost(
            "raw_spread",
            "NZDUSD",
            3.0,
            7.00,
            "stated_typical_with_pro_widening",
            "official_exness_help_3.50_per_side",
        ),
        "USDCAD": AccountSymbolCost(
            "raw_spread",
            "USDCAD",
            2.0,
            7.00,
            "stated_typical_with_pro_widening",
            "official_exness_help_3.50_per_side",
        ),
        "XAUUSD": AccountSymbolCost(
            "raw_spread",
            "XAUUSD",
            50.0,
            7.00,
            "stated_typical",
            "official_exness_help_3.50_per_side",
        ),
        "BTCUSD": AccountSymbolCost(
            "raw_spread",
            "BTCUSD",
            200.0,
            4.00,
            "stated_typical",
            "official_exness_help_2.00_per_side",
        ),
    },
    "zero": {
        "EURUSD": AccountSymbolCost(
            "zero",
            "EURUSD",
            0.0,
            5.00,
            "stated_typical_with_spike_passthrough",
            "stated_typical_2.50_per_side",
        ),
        "GBPUSD": AccountSymbolCost(
            "zero",
            "GBPUSD",
            0.0,
            6.25,
            "stated_typical_with_spike_passthrough",
            "stated_typical_3.125_per_side",
        ),
        "USDCHF": AccountSymbolCost(
            "zero",
            "USDCHF",
            0.0,
            7.00,
            "stated_typical_with_spike_passthrough",
            "stated_typical_3.50_per_side",
        ),
        "USDJPY": AccountSymbolCost(
            "zero",
            "USDJPY",
            0.0,
            5.00,
            "stated_typical_with_spike_passthrough",
            "stated_typical_2.50_per_side",
        ),
        "AUDUSD": AccountSymbolCost(
            "zero",
            "AUDUSD",
            0.0,
            7.00,
            "stated_typical_with_spike_passthrough",
            "stated_typical_3.50_per_side",
        ),
        "NZDUSD": AccountSymbolCost(
            "zero",
            "NZDUSD",
            0.0,
            8.00,
            "stated_typical_with_spike_passthrough",
            "stated_typical_4.00_per_side",
        ),
        "USDCAD": AccountSymbolCost(
            "zero",
            "USDCAD",
            0.0,
            7.00,
            "stated_typical_with_spike_passthrough",
            "stated_typical_3.50_per_side",
        ),
        "XAUUSD": AccountSymbolCost(
            "zero",
            "XAUUSD",
            20.0,
            11.00,
            "stated_typical_official_footnote",
            "official_exness_help_5.50_per_side",
        ),
        "BTCUSD": AccountSymbolCost(
            "zero",
            "BTCUSD",
            20.0,
            8.75,
            "stated_typical",
            "official_exness_help_4.375_per_side",
        ),
    },
}

# Part B pre-registered strategy -> symbol universes (35 pairs x 6 configs = 210 trials)
NEW_STRATEGY_UNIVERSES: dict[str, tuple[str, ...]] = {
    "SCALP_SESSION_ORB_M15": (
        "EURUSD",
        "GBPUSD",
        "USDJPY",
        "USDCHF",
        "AUDUSD",
        "USDCAD",
        "XAUUSD",
    ),
    "SCALP_VWAP_REVERSION_M15": (
        "XAUUSD",
        "EURUSD",
        "GBPUSD",
        "AUDUSD",
        "USDJPY",
        "BTCUSD",
    ),
    "SCALP_MACRO_IMPULSE_DRIFT_M15": (
        "EURUSD",
        "GBPUSD",
        "USDJPY",
        "USDCHF",
        "USDCAD",
        "XAUUSD",
    ),
    "SCALP_TOD_EMA_PULLBACK_M15": ("XAUUSD", "EURUSD", "GBPUSD", "USDJPY", "BTCUSD"),
    "SCALP_TOD_BREAKOUT_RETEST_M15": ("XAUUSD", "EURUSD", "GBPUSD", "USDJPY", "BTCUSD"),
    "SCALP_TOD_MEAN_REVERSION_M15": (
        "AUDUSD",
        "EURUSD",
        "GBPUSD",
        "USDCHF",
        "BTCUSD",
        "XAUUSD",
    ),
}

R2_NEW_STUDY_TRIALS = sum(len(syms) for syms in NEW_STRATEGY_UNIVERSES.values()) * len(
    R2_PARAM_GRID
)
CUMULATIVE_TRIALS_R2 = PRIOR_CUMULATIVE_TRIALS + R2_NEW_STUDY_TRIALS  # 42,975


@dataclass(frozen=True, slots=True)
class GenericSignal:
    """Strictly causal candidate setup emitted on closed bar t."""

    bar_idx: int
    ts_epoch: float
    strategy_id: str
    side: Side
    atr: float
    quote_to_usd: float


def transform_spread_series(
    pro_spreads: np.ndarray,
    spec: InstrumentSpec,
    account_type: str,
) -> np.ndarray:
    """Map recorded Exness Pro spread series (in price units) to target account type."""
    if account_type == "pro":
        return pro_spreads.copy()
    cost = EXNESS_COST_TABLE[account_type][spec.symbol]
    pro_med_pts = EXNESS_COST_TABLE["pro"][spec.symbol].typical_spread_points
    pro_med_price = pro_med_pts * spec.point_size
    target_price = cost.typical_spread_points * spec.point_size

    if account_type == "standard":
        ratio = cost.typical_spread_points / max(pro_med_pts, 1e-9)
        return np.maximum(pro_spreads * ratio, target_price)
    if account_type == "raw_spread":
        shift = max(pro_med_price - target_price, 0.0)
        return np.maximum(pro_spreads - shift, target_price)
    if account_type == "zero":
        spike_excess = np.maximum(pro_spreads - 2.0 * pro_med_price, 0.0)
        return target_price + spike_excess
    raise ValueError(f"Unknown account_type: {account_type}")


def _compute_ema(values: np.ndarray, period: int) -> np.ndarray:
    alpha = 2.0 / (period + 1.0)
    out = np.empty_like(values, dtype=np.float64)
    out[0] = values[0]
    for i in range(1, len(values)):
        out[i] = alpha * values[i] + (1.0 - alpha) * out[i - 1]
    return out


def _compute_atr14(
    highs: np.ndarray, lows: np.ndarray, closes: np.ndarray
) -> np.ndarray:
    n = len(closes)
    tr = np.empty(n, dtype=np.float64)
    tr[0] = highs[0] - lows[0]
    for i in range(1, n):
        tr[i] = max(
            highs[i] - lows[i],
            abs(highs[i] - closes[i - 1]),
            abs(lows[i] - closes[i - 1]),
        )
    atr = np.full(n, np.nan, dtype=np.float64)
    if n < 14:
        return atr
    atr[13] = float(np.mean(tr[:14]))
    for i in range(14, n):
        atr[i] = (atr[i - 1] * 13.0 + tr[i]) / 14.0
    return atr


def extract_new_causal_signals(
    df: pd.DataFrame,
    spec: InstrumentSpec,
    r1_signals: list[Any],
) -> dict[str, list[GenericSignal]]:
    """Extract all pre-registered Part B causal signals for one symbol."""
    out: dict[str, list[GenericSignal]] = {
        strat: []
        for strat, syms in NEW_STRATEGY_UNIVERSES.items()
        if spec.symbol in syms
    }
    if not out:
        return out

    ts_list = [ts.to_pydatetime().replace(tzinfo=UTC) for ts in df["ts"]]
    ts_epochs = np.array([t.timestamp() for t in ts_list], dtype=np.float64)
    opens = df["open"].to_numpy(dtype=np.float64)
    highs = df["high"].to_numpy(dtype=np.float64)
    lows = df["low"].to_numpy(dtype=np.float64)
    closes = df["close"].to_numpy(dtype=np.float64)
    volumes = np.maximum(df["volume"].to_numpy(dtype=np.float64), 1.0)
    n = len(df)

    atr14 = _compute_atr14(highs, lows, closes)
    ema20 = _compute_ema(closes, 20)
    ema50 = _compute_ema(closes, 50)

    for sig in r1_signals:
        t = ts_list[sig.bar_idx]
        hour = t.hour
        kind_val = sig.kind.value
        if (
            "SCALP_TOD_EMA_PULLBACK_M15" in out
            and kind_val == "SCALP_EMA_PULLBACK"
            and 7 <= hour < 17
        ):
            out["SCALP_TOD_EMA_PULLBACK_M15"].append(
                GenericSignal(
                    bar_idx=sig.bar_idx,
                    ts_epoch=sig.ts_epoch,
                    strategy_id="SCALP_TOD_EMA_PULLBACK_M15",
                    side=sig.side,
                    atr=sig.atr,
                    quote_to_usd=sig.quote_to_usd,
                )
            )
        elif (
            "SCALP_TOD_BREAKOUT_RETEST_M15" in out
            and kind_val == "SCALP_BREAKOUT_RETEST"
            and 7 <= hour < 17
        ):
            out["SCALP_TOD_BREAKOUT_RETEST_M15"].append(
                GenericSignal(
                    bar_idx=sig.bar_idx,
                    ts_epoch=sig.ts_epoch,
                    strategy_id="SCALP_TOD_BREAKOUT_RETEST_M15",
                    side=sig.side,
                    atr=sig.atr,
                    quote_to_usd=sig.quote_to_usd,
                )
            )
        elif (
            "SCALP_TOD_MEAN_REVERSION_M15" in out
            and kind_val == "SCALP_MEAN_REVERSION_SCALP"
            and (hour < 7 or 16 <= hour < 21)
        ):
            out["SCALP_TOD_MEAN_REVERSION_M15"].append(
                GenericSignal(
                    bar_idx=sig.bar_idx,
                    ts_epoch=sig.ts_epoch,
                    strategy_id="SCALP_TOD_MEAN_REVERSION_M15",
                    side=sig.side,
                    atr=sig.atr,
                    quote_to_usd=sig.quote_to_usd,
                )
            )

    need_orb = "SCALP_SESSION_ORB_M15" in out
    need_vwap = "SCALP_VWAP_REVERSION_M15" in out
    need_macro = "SCALP_MACRO_IMPULSE_DRIFT_M15" in out

    cur_day = None
    cum_pv = 0.0
    cum_v = 0.0
    lon_hi, lon_lo, lon_bars, lon_fired = -1e18, 1e18, 0, False
    ny_hi, ny_lo, ny_bars, ny_fired = -1e18, 1e18, 0, False

    for i in range(60, n - 1):
        t = ts_list[i]
        day = t.date()
        if day != cur_day:
            cur_day = day
            cum_pv = 0.0
            cum_v = 0.0
            lon_hi, lon_lo, lon_bars, lon_fired = -1e18, 1e18, 0, False
            ny_hi, ny_lo, ny_bars, ny_fired = -1e18, 1e18, 0, False

        o = float(opens[i])
        h = float(highs[i])
        lo = float(lows[i])
        c = float(closes[i])
        v = float(volumes[i])
        tp_bar = (h + lo + c) / 3.0
        cum_pv += tp_bar * v
        cum_v += v
        vwap = cum_pv / max(cum_v, 1e-9)

        atr = float(atr14[i])
        if not math.isfinite(atr) or atr <= 0.0:
            continue
        if is_rollover_blackout(t, symbol=spec.symbol):
            continue

        q2u = 1.0 if spec.quote_is_usd else (1.0 / max(c, 1e-9))
        bar_range = max(h - lo, 1e-12)
        body = abs(c - o)
        hour = t.hour
        minute = t.minute

        if need_orb:
            if hour == 7:
                lon_hi = max(lon_hi, h)
                lon_lo = min(lon_lo, lo)
                lon_bars += 1
            elif 8 <= hour < 11 and lon_bars >= 3 and not lon_fired:
                or_w = lon_hi - lon_lo
                if 0.4 * atr <= or_w <= 2.2 * atr and body >= 0.5 * bar_range:
                    if c > lon_hi and c > o:
                        out["SCALP_SESSION_ORB_M15"].append(
                            GenericSignal(
                                i,
                                float(ts_epochs[i]),
                                "SCALP_SESSION_ORB_M15",
                                Side.LONG,
                                atr,
                                q2u,
                            )
                        )
                        lon_fired = True
                    elif c < lon_lo and c < o:
                        out["SCALP_SESSION_ORB_M15"].append(
                            GenericSignal(
                                i,
                                float(ts_epochs[i]),
                                "SCALP_SESSION_ORB_M15",
                                Side.SHORT,
                                atr,
                                q2u,
                            )
                        )
                        lon_fired = True

            if hour == 13:
                ny_hi = max(ny_hi, h)
                ny_lo = min(ny_lo, lo)
                ny_bars += 1
            elif 14 <= hour < 17 and ny_bars >= 3 and not ny_fired:
                or_w = ny_hi - ny_lo
                if 0.4 * atr <= or_w <= 2.2 * atr and body >= 0.5 * bar_range:
                    if c > ny_hi and c > o:
                        out["SCALP_SESSION_ORB_M15"].append(
                            GenericSignal(
                                i,
                                float(ts_epochs[i]),
                                "SCALP_SESSION_ORB_M15",
                                Side.LONG,
                                atr,
                                q2u,
                            )
                        )
                        ny_fired = True
                    elif c < ny_lo and c < o:
                        out["SCALP_SESSION_ORB_M15"].append(
                            GenericSignal(
                                i,
                                float(ts_epochs[i]),
                                "SCALP_SESSION_ORB_M15",
                                Side.SHORT,
                                atr,
                                q2u,
                            )
                        )
                        ny_fired = True

        if need_vwap and 7 <= hour < 20:
            trend_sep = abs(float(ema20[i]) - float(ema50[i]))
            if trend_sep <= 1.5 * atr:
                dist = c - vwap
                if dist <= -2.0 * atr and c > o and (c - lo) >= 0.5 * bar_range:
                    out["SCALP_VWAP_REVERSION_M15"].append(
                        GenericSignal(
                            i,
                            float(ts_epochs[i]),
                            "SCALP_VWAP_REVERSION_M15",
                            Side.LONG,
                            atr,
                            q2u,
                        )
                    )
                elif dist >= 2.0 * atr and c < o and (h - c) >= 0.5 * bar_range:
                    out["SCALP_VWAP_REVERSION_M15"].append(
                        GenericSignal(
                            i,
                            float(ts_epochs[i]),
                            "SCALP_VWAP_REVERSION_M15",
                            Side.SHORT,
                            atr,
                            q2u,
                        )
                    )

        if (
            need_macro
            and ((hour == 12 and minute == 30) or (hour == 13 and minute == 30))
            and bar_range >= 2.0 * atr
            and body >= 0.6 * bar_range
        ):
            side = Side.LONG if c > o else Side.SHORT
            out["SCALP_MACRO_IMPULSE_DRIFT_M15"].append(
                GenericSignal(
                    i,
                    float(ts_epochs[i]),
                    "SCALP_MACRO_IMPULSE_DRIFT_M15",
                    side,
                    atr,
                    q2u,
                )
            )

    return out


def simulate_config_r2(
    signals: list[GenericSignal],
    *,
    ts_epochs: np.ndarray,
    opens: np.ndarray,
    highs: np.ndarray,
    lows: np.ndarray,
    closes: np.ndarray,
    spreads: np.ndarray,
    spec: InstrumentSpec,
    commission_rt_usd: float,
    stop_atr_mult: float,
    target_rr_mult: float,
    max_hold_bars: int,
    start_epoch: float,
    end_epoch: float,
) -> list[SimTrade]:
    """Simulate one (strategy, config, account_type) with full costs."""
    trades: list[SimTrade] = []
    n_bars = len(opens)
    slip_side = SLIPPAGE_POINTS_PER_SIDE * spec.point_size
    last_exit_idx = -1

    for sig in signals:
        if sig.ts_epoch < start_epoch or sig.ts_epoch > end_epoch:
            continue
        entry_idx = sig.bar_idx + 1
        if entry_idx <= last_exit_idx or entry_idx >= n_bars:
            continue
        if ts_epochs[entry_idx] > end_epoch:
            continue

        sp = float(spreads[entry_idx])
        if sig.atr <= 0.0 or (sp / sig.atr) > 0.25:
            continue

        stop_dist = max(sig.atr * stop_atr_mult, sp * 4.0)
        target_dist = stop_dist * target_rr_mult

        exp = compute_cost_adjusted_expectancy(
            stop_distance=stop_dist,
            target_distance=target_dist,
            spread_price=sp,
            point_size=spec.point_size,
            contract_size=spec.contract_size,
            lots=MIN_LOT,
            quote_to_usd=sig.quote_to_usd,
            commission_per_lot_usd=commission_rt_usd,
            expected_slippage_points=SLIPPAGE_POINTS_PER_SIDE,
            win_prob_estimate=0.36,
            min_net_rr=2.5,
            max_cost_to_reward_ratio=0.35,
        )
        if exp.net_rr < 2.5 or exp.cost_to_reward_ratio > 0.35:
            continue

        mid_open = float(opens[entry_idx])
        comm_price = commission_rt_usd / (spec.contract_size * sig.quote_to_usd)
        rt_cost_price = sp + 2.0 * slip_side + comm_price
        min_lot_risk_usd = (
            (stop_dist + rt_cost_price)
            * spec.contract_size
            * MIN_LOT
            * sig.quote_to_usd
        )
        feasible = min_lot_risk_usd <= MAX_RISK_USD

        is_long = sig.side is Side.LONG
        entry_fill = (mid_open + sp + slip_side) if is_long else (mid_open - slip_side)
        sl = (entry_fill - stop_dist) if is_long else (entry_fill + stop_dist)
        tp = (entry_fill + target_dist) if is_long else (entry_fill - target_dist)

        exit_idx = min(entry_idx + max_hold_bars - 1, n_bars - 1)
        exit_fill: float | None = None
        for j in range(entry_idx, exit_idx + 1):
            if ts_epochs[j] > end_epoch:
                exit_idx = j
                break
            hi = float(highs[j])
            lo = float(lows[j])
            sp_j = float(spreads[j])
            if is_long:
                if lo <= sl:
                    exit_fill = sl - slip_side
                    exit_idx = j
                    break
                if hi >= tp:
                    exit_fill = tp - slip_side
                    exit_idx = j
                    break
            else:
                if (hi + sp_j) >= sl:
                    exit_fill = sl + slip_side
                    exit_idx = j
                    break
                if (lo + sp_j) <= tp:
                    exit_fill = tp + slip_side
                    exit_idx = j
                    break

        if exit_fill is None:
            sp_end = float(spreads[exit_idx])
            c_end = float(closes[exit_idx])
            exit_fill = (c_end - slip_side) if is_long else (c_end + sp_end + slip_side)

        gross_move = (exit_fill - entry_fill) if is_long else (entry_fill - exit_fill)
        net_move = gross_move - comm_price
        net_r = net_move / stop_dist
        cost_r = rt_cost_price / stop_dist
        gross_r = net_r + cost_r

        net_pnl_usd_1pct = MAX_RISK_USD * net_r
        net_pnl_usd_minlot = net_move * spec.contract_size * MIN_LOT * sig.quote_to_usd

        trades.append(
            SimTrade(
                entry_epoch=float(ts_epochs[entry_idx]),
                exit_epoch=float(ts_epochs[exit_idx]),
                net_r=float(net_r),
                gross_r=float(gross_r),
                cost_r=float(cost_r),
                min_lot_risk_usd=float(min_lot_risk_usd),
                feasible_at_54=bool(feasible),
                net_pnl_usd_1pct=float(net_pnl_usd_1pct),
                net_pnl_usd_minlot=float(net_pnl_usd_minlot),
                holding_bars=int(exit_idx - entry_idx + 1),
            )
        )
        last_exit_idx = exit_idx

    return trades


def _run_wf_for_strategy(
    *,
    strategy_id: str,
    part: str,
    signals: list[GenericSignal],
    param_grid: tuple[tuple[float, float], ...],
    study_trials: int,
    ts_epochs: np.ndarray,
    opens: np.ndarray,
    highs: np.ndarray,
    lows: np.ndarray,
    closes: np.ndarray,
    spreads: np.ndarray,
    spec: InstrumentSpec,
    account_type: str,
) -> dict[str, Any]:
    """Run 4-fold anchored walk-forward + CSCV PBO for one pair/account."""
    cost_spec = EXNESS_COST_TABLE[account_type][spec.symbol]
    max_hold = 96

    oos_trades_all: list[SimTrade] = []
    fold_reports: list[dict[str, Any]] = []

    for fold_name, is_s, is_e, oos_s, oos_e in FOLDS:
        is_start_ep = is_s.timestamp()
        is_end_ep = is_e.timestamp()
        oos_start_ep = oos_s.timestamp()
        oos_end_ep = oos_e.timestamp()

        best_cfg = param_grid[0]
        best_score = -1e9
        best_is_n = 0
        for stop_m, rr_m in param_grid:
            is_tr = simulate_config_r2(
                signals,
                ts_epochs=ts_epochs,
                opens=opens,
                highs=highs,
                lows=lows,
                closes=closes,
                spreads=spreads,
                spec=spec,
                commission_rt_usd=cost_spec.commission_rt_usd,
                stop_atr_mult=stop_m,
                target_rr_mult=rr_m,
                max_hold_bars=max_hold,
                start_epoch=is_start_ep,
                end_epoch=is_end_ep,
            )
            if len(is_tr) < 15:
                continue
            s = summarize_trades(is_tr)
            if s["sharpe_annual"] > best_score:
                best_score = s["sharpe_annual"]
                best_cfg = (stop_m, rr_m)
                best_is_n = len(is_tr)

        oos_tr = simulate_config_r2(
            signals,
            ts_epochs=ts_epochs,
            opens=opens,
            highs=highs,
            lows=lows,
            closes=closes,
            spreads=spreads,
            spec=spec,
            commission_rt_usd=cost_spec.commission_rt_usd,
            stop_atr_mult=best_cfg[0],
            target_rr_mult=best_cfg[1],
            max_hold_bars=max_hold,
            start_epoch=oos_start_ep,
            end_epoch=oos_end_ep,
        )
        oos_trades_all.extend(oos_tr)
        f_sum = summarize_trades(oos_tr)
        fold_reports.append(
            {
                "fold": fold_name,
                "selected_stop_atr": best_cfg[0],
                "selected_target_rr": best_cfg[1],
                "is_trades": best_is_n,
                "oos_trades": int(f_sum["trades"]),
                "oos_net_expectancy_r": round(f_sum["net_expectancy_r"], 5),
            }
        )

    oos_span_start = FOLDS[0][3].timestamp()
    oos_span_end = min(FOLDS[-1][4].timestamp(), float(ts_epochs[-1]))
    block_edges = np.linspace(oos_span_start, oos_span_end, 9)
    block_mat = np.zeros((len(param_grid), 8), dtype=np.float64)
    for c_idx, (stop_m, rr_m) in enumerate(param_grid):
        all_tr = simulate_config_r2(
            signals,
            ts_epochs=ts_epochs,
            opens=opens,
            highs=highs,
            lows=lows,
            closes=closes,
            spreads=spreads,
            spec=spec,
            commission_rt_usd=cost_spec.commission_rt_usd,
            stop_atr_mult=stop_m,
            target_rr_mult=rr_m,
            max_hold_bars=max_hold,
            start_epoch=oos_span_start,
            end_epoch=oos_span_end,
        )
        for tr in all_tr:
            b = int(np.searchsorted(block_edges, tr.entry_epoch, side="right") - 1)
            b = max(0, min(7, b))
            block_mat[c_idx, b] += tr.net_r
    pbo = compute_cscv_pbo(block_mat)

    agg = summarize_trades(oos_trades_all)
    net_rs = np.array([t.net_r for t in oos_trades_all], dtype=np.float64)
    dsr_study = deflated_sharpe_ratio(net_rs, n_trials=study_trials)
    dsr_cum = deflated_sharpe_ratio(net_rs, n_trials=CUMULATIVE_TRIALS_R2)

    passed = (
        agg["trades"] >= 30
        and agg["net_expectancy_r"] > 0.0
        and agg["net_expectancy_usd_1pct"] > 0.0
        and agg["profit_factor"] > 1.0
        and dsr_cum >= 0.95
        and pbo < 0.50
        and agg["min_lot_feasibility_pct"] >= 50.0
    )

    return {
        "part": part,
        "account_type": account_type,
        "strategy_id": strategy_id,
        "symbol": spec.symbol,
        "timeframe": "M15",
        "commission_rt_usd": cost_spec.commission_rt_usd,
        "typical_spread_points": cost_spec.typical_spread_points,
        "spread_basis": cost_spec.spread_basis,
        "oos_trades": int(agg["trades"]),
        "win_rate": round(agg["win_rate"], 4),
        "net_expectancy_r": round(agg["net_expectancy_r"], 5),
        "gross_expectancy_r": round(agg["gross_expectancy_r"], 5),
        "mean_cost_r": round(agg["avg_cost_r"], 5),
        "net_expectancy_usd_1pct": round(agg["net_expectancy_usd_1pct"], 4),
        "net_expectancy_usd_minlot": round(agg["net_expectancy_usd_minlot"], 4),
        "profit_factor": round(agg["profit_factor"], 4),
        "sharpe_ann": round(agg["sharpe_annual"], 4),
        "max_dd_pct": round(agg["max_drawdown_pct"], 2),
        "dsr_study": round(dsr_study, 4),
        "dsr_cumulative": round(dsr_cum, 4),
        "pbo": round(pbo, 4),
        "min_lot_feasibility_pct": round(agg["min_lot_feasibility_pct"], 2),
        "median_min_lot_risk_usd": round(agg["median_min_lot_risk_usd"], 4),
        "min_balance_required_usd": round(agg["min_balance_required_usd"], 2),
        "passed": bool(passed),
        "folds": fold_reports,
    }


def evaluate_symbol_all_accounts(spec: InstrumentSpec) -> list[dict[str, Any]]:
    """Worker: extract signals once per symbol, evaluate all 4 account types."""
    df = load_series(spec, "M15")
    r1_sigs, ts_epochs, opens, highs, lows, closes, pro_spreads = extract_signals(
        df, spec, "M15"
    )
    new_sigs_by_strat = extract_new_causal_signals(df, spec, r1_sigs)

    r1_by_strat: dict[str, list[GenericSignal]] = {
        f"{k.value}_M15": [] for k in R1_STRATEGY_KINDS
    }
    for sig in r1_sigs:
        sid = f"{sig.kind.value}_M15"
        r1_by_strat[sid].append(
            GenericSignal(
                bar_idx=sig.bar_idx,
                ts_epoch=sig.ts_epoch,
                strategy_id=sid,
                side=sig.side,
                atr=sig.atr,
                quote_to_usd=sig.quote_to_usd,
            )
        )

    rows: list[dict[str, Any]] = []
    for acct in ACCOUNT_TYPES:
        acct_spreads = transform_spread_series(pro_spreads, spec, acct)
        for sid, sigs in r1_by_strat.items():
            rows.append(
                _run_wf_for_strategy(
                    strategy_id=sid,
                    part="part_a_r1_reeval",
                    signals=sigs,
                    param_grid=R1_PARAM_GRID,
                    study_trials=R1_STUDY_TRIALS,
                    ts_epochs=ts_epochs,
                    opens=opens,
                    highs=highs,
                    lows=lows,
                    closes=closes,
                    spreads=acct_spreads,
                    spec=spec,
                    account_type=acct,
                )
            )
        for sid, sigs in new_sigs_by_strat.items():
            rows.append(
                _run_wf_for_strategy(
                    strategy_id=sid,
                    part="part_b_new_r2",
                    signals=sigs,
                    param_grid=R2_PARAM_GRID,
                    study_trials=R2_NEW_STUDY_TRIALS,
                    ts_epochs=ts_epochs,
                    opens=opens,
                    highs=highs,
                    lows=lows,
                    closes=closes,
                    spreads=acct_spreads,
                    spec=spec,
                    account_type=acct,
                )
            )
    return rows


def sha256_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def update_evidence_registry_if_passed(
    all_rows: list[dict[str, Any]],
    generated_utc: str,
) -> dict[str, Any]:
    """Update evidence_registry.json ONLY with pairs clearing all criteria."""
    passed_rows = [r for r in all_rows if r["passed"]]
    best_by_pair: dict[tuple[str, str], dict[str, Any]] = {}
    for r in passed_rows:
        key = (r["strategy_id"], r["symbol"])
        if (
            key not in best_by_pair
            or r["dsr_cumulative"] > best_by_pair[key]["dsr_cumulative"]
        ):
            best_by_pair[key] = r

    approved = [
        {
            "strategy_id": r["strategy_id"],
            "symbol": r["symbol"],
            "timeframe": r["timeframe"],
            "qualifying_account_type": r["account_type"],
            "oos_trades": r["oos_trades"],
            "oos_expectancy_r": r["net_expectancy_r"],
            "oos_profit_factor": r["profit_factor"],
            "oos_sharpe": r["sharpe_ann"],
            "deflated_sharpe_ratio": r["dsr_cumulative"],
            "dsr_study": r["dsr_study"],
            "pbo": r["pbo"],
            "min_lot_feasibility_pct": r["min_lot_feasibility_pct"],
            "passed": True,
        }
        for r in sorted(
            best_by_pair.values(),
            key=lambda x: (-x["dsr_cumulative"], x["strategy_id"]),
        )
    ]

    payload: dict[str, Any] = {
        "schema_version": "1.0.0",
        "generated_utc": generated_utc,
        "preregistration_doc": "research/scalping/PREREGISTRATION_R2.md",
        "results_doc": "research/scalping/results_r2/RESULTS_R2.md",
        "reference_account": (
            "Exness Demo ($504.31, multi-account: standard/pro/raw_spread/zero)"
        ),
        "verdict": "APPROVED_SUBSET" if approved else "NO_TRADE",
        "trials_study": R2_NEW_STUDY_TRIALS,
        "trials_cumulative": CUMULATIVE_TRIALS_R2,
        "pairs_evaluated": len(all_rows),
        "pairs_passed": len(approved),
        "approved_pairs": approved,
    }
    canonical = json.dumps(payload, sort_keys=True, separators=(",", ":")).encode(
        "utf-8"
    )
    payload["registry_sha256"] = hashlib.sha256(canonical).hexdigest()
    return payload


def write_results_r2_markdown(
    all_rows: list[dict[str, Any]],
    generated_utc: str,
    out_path: Path,
) -> None:
    passed = [r for r in all_rows if r["passed"]]
    verdict = (
        f"PASS — {len(passed)} (STRATEGY, SYMBOL, ACCOUNT) COMBINATIONS PASSED"
        if passed
        else (
            "NO TRADE — ZERO PAIRS PASSED PRE-REGISTERED CRITERIA "
            "UNDER ANY EXNESS ACCOUNT TYPE"
        )
    )

    lines: list[str] = [
        "# Scalping Edge Search Round 2 — Multi-Account Walk-Forward Results",
        "",
        f"- **Generated (UTC):** {generated_utc}",
        f"- **Reference Balance:** `${ACCOUNT_BALANCE_USD:.2f}` "
        f"(1% risk = `${MAX_RISK_USD:.4f}`, min lot `0.01`)",
        f"- **Verdict:** **{verdict}**",
        f"- **Evaluations:** {len(all_rows)} total "
        "(45 R1 M15 + 35 R2 new pairs x 4 Exness accounts)",
        f"- **Trials counted:** {R2_NEW_STUDY_TRIALS} new Round-2 alpha trials; "
        f"{CUMULATIVE_TRIALS_R2:,} cumulative APEX trials",
        f"- **Passing ALL criteria:** **{len(passed)} / {len(all_rows)}**",
        "",
        "## Account-Type Summary (All 80 StrategyxSymbol Pairs per Account)",
        "",
        "| Account Type | Pairs | Pos Exp & >=30 Tr | Mean Net Exp (R) | "
        "Best Net Exp (R) | Best Sharpe | Best DSR (Study) | Best DSR (Cum) | "
        "Mean $504 Feas% | Passed |",
        "|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for acct in ACCOUNT_TYPES:
        sub = [r for r in all_rows if r["account_type"] == acct]
        pos = [r for r in sub if r["oos_trades"] >= 30 and r["net_expectancy_r"] > 0]
        mean_exp = float(np.mean([r["net_expectancy_r"] for r in sub])) if sub else 0.0
        best_exp = max((r["net_expectancy_r"] for r in sub), default=0.0)
        best_sh = max((r["sharpe_ann"] for r in sub), default=0.0)
        best_dsr_s = max((r["dsr_study"] for r in sub), default=0.0)
        best_dsr_c = max((r["dsr_cumulative"] for r in sub), default=0.0)
        mean_feas = (
            float(np.mean([r["min_lot_feasibility_pct"] for r in sub])) if sub else 0.0
        )
        n_pass = sum(1 for r in sub if r["passed"])
        lines.append(
            f"| {acct} | {len(sub)} | {len(pos)} | {mean_exp:+.4f} | {best_exp:+.4f} | "
            f"{best_sh:+.2f} | {best_dsr_s:.4f} | {best_dsr_c:.4f} | "
            f"{mean_feas:.1f}% | {n_pass} |"
        )

    for acct in ACCOUNT_TYPES:
        sub = [
            r for r in all_rows if r["account_type"] == acct and r["oos_trades"] >= 30
        ]
        sub.sort(
            key=lambda r: (r["dsr_cumulative"], r["net_expectancy_r"]), reverse=True
        )
        lines.extend(
            [
                "",
                f"## Top 8 Candidates — Exness `{acct}` (OOS Trades >= 30)",
                "",
                "| Part | Strategy | Symbol | OOS Tr | Net Exp (R) | Net Exp ($) | "
                "PF | Sharpe | DSR (Study) | DSR (Cum) | PBO | $504 Feas% | Pass |",
                "|---|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---|",
            ]
        )
        for r in sub[:8]:
            part_lbl = "R1" if r["part"] == "part_a_r1_reeval" else "R2"
            lines.append(
                f"| {part_lbl} | {r['strategy_id']} | {r['symbol']} | "
                f"{r['oos_trades']} | {r['net_expectancy_r']:+.4f} | "
                f"${r['net_expectancy_usd_1pct']:+.3f} | "
                f"{r['profit_factor']:.2f} | {r['sharpe_ann']:+.2f} | "
                f"{r['dsr_study']:.4f} | {r['dsr_cumulative']:.4f} | "
                f"{r['pbo']:.2f} | {r['min_lot_feasibility_pct']:.1f}% | "
                f"{'PASS' if r['passed'] else 'FAIL'} |"
            )

    out_path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def main() -> None:
    t0 = time.perf_counter()
    RESULTS_R2_DIR.mkdir(parents=True, exist_ok=True)
    generated_utc = datetime.now(tz=UTC).isoformat()

    all_rows: list[dict[str, Any]] = []
    with ProcessPoolExecutor(max_workers=8) as pool:
        futures = [
            pool.submit(evaluate_symbol_all_accounts, spec) for spec in M15_UNIVERSE
        ]
        for fut in futures:
            all_rows.extend(fut.result())

    all_rows.sort(
        key=lambda r: (r["account_type"], -r["dsr_cumulative"], -r["net_expectancy_r"])
    )

    json_path = RESULTS_R2_DIR / "walkforward_r2_results.json"
    json_path.write_text(
        json.dumps(
            {
                "generated_utc": generated_utc,
                "reference_balance_usd": ACCOUNT_BALANCE_USD,
                "r2_new_study_trials": R2_NEW_STUDY_TRIALS,
                "cumulative_trials": CUMULATIVE_TRIALS_R2,
                "account_types": list(ACCOUNT_TYPES),
                "rows": all_rows,
            },
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )

    csv_path = RESULTS_R2_DIR / "summary_r2_table.csv"
    fieldnames = [
        "part",
        "account_type",
        "strategy_id",
        "symbol",
        "timeframe",
        "commission_rt_usd",
        "typical_spread_points",
        "oos_trades",
        "win_rate",
        "net_expectancy_r",
        "gross_expectancy_r",
        "mean_cost_r",
        "net_expectancy_usd_1pct",
        "net_expectancy_usd_minlot",
        "profit_factor",
        "sharpe_ann",
        "max_dd_pct",
        "dsr_study",
        "dsr_cumulative",
        "pbo",
        "min_lot_feasibility_pct",
        "median_min_lot_risk_usd",
        "min_balance_required_usd",
        "passed",
    ]
    with csv_path.open("w", newline="", encoding="utf-8") as fh:
        writer = csv.DictWriter(fh, fieldnames=fieldnames)
        writer.writeheader()
        for r in all_rows:
            writer.writerow({k: r[k] for k in fieldnames})

    md_path = RESULTS_R2_DIR / "RESULTS_R2.md"
    write_results_r2_markdown(all_rows, generated_utc, md_path)

    registry = update_evidence_registry_if_passed(all_rows, generated_utc)
    REGISTRY_PATH.write_text(json.dumps(registry, indent=2) + "\n", encoding="utf-8")

    sums_path = RESULTS_R2_DIR / "SHA256SUMS.txt"
    artifact_paths = [json_path, csv_path, md_path, REGISTRY_PATH]
    sums_lines = [
        f"{sha256_file(p)}  {p.relative_to(REPO_ROOT)}" for p in artifact_paths
    ]
    sums_path.write_text("\n".join(sums_lines) + "\n", encoding="utf-8")

    elapsed = time.perf_counter() - t0
    n_pass = sum(1 for r in all_rows if r["passed"])
    print(
        f"Round 2 complete in {elapsed:.1f}s | rows={len(all_rows)} | "
        f"new_trials={R2_NEW_STUDY_TRIALS} | "
        f"cum_trials={CUMULATIVE_TRIALS_R2} | passed={n_pass}"
    )


if __name__ == "__main__":
    main()
