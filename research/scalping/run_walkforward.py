"""Pre-registered multi-fold walk-forward edge test for APEX scalping detectors.

Invokes the actual PulseScanner (src/apex/scalping/scanner.py) and
compute_cost_adjusted_expectancy (src/apex/scalping/costs.py) on valid
post-2021-07 intraday data (Exness MT5 M15 + Gate 3 M15 & M1->M5).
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

from apex.domain import AssetClass, Bar, Side, Timeframe
from apex.scalping.costs import compute_cost_adjusted_expectancy
from apex.scalping.scanner import PulseScanner, ScalpingScannerConfig
from apex.scalping.types import MarketSnapshot, ScalpingStrategyKind

REPO_ROOT = Path(__file__).resolve().parents[2]
RESULTS_DIR = Path(__file__).resolve().parent / "results"
REGISTRY_PATH = Path(__file__).resolve().parent / "evidence_registry.json"
EXNESS_DIR = Path("/workspace/apex-research/exness-data/parquet")
GATE3_DIR = Path("/workspace/apex-research/gate3/data/parquet")

ACCOUNT_BALANCE_USD = 54.31
RISK_FRACTION = 0.01
MAX_RISK_USD = ACCOUNT_BALANCE_USD * RISK_FRACTION
MIN_LOT = 0.01
COMMISSION_PER_LOT_USD = 0.0
SLIPPAGE_POINTS_PER_SIDE = 2.0
EULER_MASCHERONI = 0.5772156649015329

PRIOR_APEX_TRIALS = 42_000
STOP_ATR_GRID: tuple[float, ...] = (1.0, 1.2, 1.5)
TARGET_RR_GRID: tuple[float, ...] = (2.6, 2.8, 3.2)
PARAM_GRID: tuple[tuple[float, float], ...] = tuple(
    itertools.product(STOP_ATR_GRID, TARGET_RR_GRID)
)
STRATEGY_KINDS: tuple[ScalpingStrategyKind, ...] = (
    ScalpingStrategyKind.EMA_PULLBACK,
    ScalpingStrategyKind.MOMENTUM_SCALP,
    ScalpingStrategyKind.BREAKOUT_RETEST,
    ScalpingStrategyKind.LIQUIDITY_SWEEP,
    ScalpingStrategyKind.MEAN_REVERSION_SCALP,
)

FOLDS: tuple[tuple[str, datetime, datetime, datetime, datetime], ...] = (
    (
        "fold_1",
        datetime(2022, 12, 20, tzinfo=UTC),
        datetime(2023, 12, 30, 23, 59, tzinfo=UTC),
        datetime(2024, 1, 1, tzinfo=UTC),
        datetime(2024, 9, 30, 23, 59, tzinfo=UTC),
    ),
    (
        "fold_2",
        datetime(2022, 12, 20, tzinfo=UTC),
        datetime(2024, 9, 29, 23, 59, tzinfo=UTC),
        datetime(2024, 10, 1, tzinfo=UTC),
        datetime(2025, 6, 30, 23, 59, tzinfo=UTC),
    ),
    (
        "fold_3",
        datetime(2022, 12, 20, tzinfo=UTC),
        datetime(2025, 6, 29, 23, 59, tzinfo=UTC),
        datetime(2025, 7, 1, tzinfo=UTC),
        datetime(2026, 3, 31, 23, 59, tzinfo=UTC),
    ),
    (
        "fold_4",
        datetime(2022, 12, 20, tzinfo=UTC),
        datetime(2026, 3, 30, 23, 59, tzinfo=UTC),
        datetime(2026, 4, 1, tzinfo=UTC),
        datetime(2026, 12, 31, 23, 59, tzinfo=UTC),
    ),
)

WINDOW_START = datetime(2022, 12, 20, tzinfo=UTC)


@dataclass(frozen=True, slots=True)
class InstrumentSpec:
    """Broker contract and spread specification for one evaluated symbol."""

    symbol: str
    asset_class: AssetClass
    point_size: float
    pip_size: float
    contract_size: float
    quote_is_usd: bool
    default_spread_points: float
    exness_m15_path: Path | None = None
    gate3_m15_path: Path | None = None
    gate3_m1_path: Path | None = None
    gate3_spread_path: Path | None = None


M15_UNIVERSE: tuple[InstrumentSpec, ...] = (
    InstrumentSpec(
        "EURUSD",
        AssetClass.FX,
        0.00001,
        0.0001,
        100_000.0,
        True,
        6.0,
        exness_m15_path=EXNESS_DIR / "EURUSD" / "EURUSD_M15.parquet",
        gate3_m1_path=GATE3_DIR / "histdata" / "EURUSD" / "EURUSD_M1.parquet",
        gate3_spread_path=GATE3_DIR
        / "spreads"
        / "EURUSD"
        / "EURUSD_M15_spread.parquet",
    ),
    InstrumentSpec(
        "GBPUSD",
        AssetClass.FX,
        0.00001,
        0.0001,
        100_000.0,
        True,
        7.0,
        exness_m15_path=EXNESS_DIR / "GBPUSD" / "GBPUSD_M15.parquet",
        gate3_m1_path=GATE3_DIR / "histdata" / "GBPUSD" / "GBPUSD_M1.parquet",
        gate3_spread_path=GATE3_DIR
        / "spreads"
        / "GBPUSD"
        / "GBPUSD_M15_spread.parquet",
    ),
    InstrumentSpec(
        "USDCHF",
        AssetClass.FX,
        0.00001,
        0.0001,
        100_000.0,
        False,
        8.0,
        exness_m15_path=EXNESS_DIR / "USDCHF" / "USDCHF_M15.parquet",
        gate3_m1_path=GATE3_DIR / "histdata" / "USDCHF" / "USDCHF_M1.parquet",
        gate3_spread_path=GATE3_DIR
        / "spreads"
        / "USDCHF"
        / "USDCHF_M15_spread.parquet",
    ),
    InstrumentSpec(
        "USDJPY",
        AssetClass.FX,
        0.001,
        0.01,
        100_000.0,
        False,
        6.0,
        exness_m15_path=EXNESS_DIR / "USDJPY" / "USDJPY_M15.parquet",
        gate3_m1_path=GATE3_DIR / "histdata" / "USDJPY" / "USDJPY_M1.parquet",
        gate3_spread_path=GATE3_DIR
        / "spreads"
        / "USDJPY"
        / "USDJPY_M15_spread.parquet",
    ),
    InstrumentSpec(
        "AUDUSD",
        AssetClass.FX,
        0.00001,
        0.0001,
        100_000.0,
        True,
        7.0,
        gate3_m15_path=GATE3_DIR / "histdata" / "AUDUSD" / "AUDUSD_M15.parquet",
        gate3_m1_path=GATE3_DIR / "histdata" / "AUDUSD" / "AUDUSD_M1.parquet",
        gate3_spread_path=GATE3_DIR
        / "spreads"
        / "AUDUSD"
        / "AUDUSD_M15_spread.parquet",
    ),
    InstrumentSpec(
        "NZDUSD",
        AssetClass.FX,
        0.00001,
        0.0001,
        100_000.0,
        True,
        9.0,
        gate3_m15_path=GATE3_DIR / "histdata" / "NZDUSD" / "NZDUSD_M15.parquet",
        gate3_m1_path=GATE3_DIR / "histdata" / "NZDUSD" / "NZDUSD_M1.parquet",
        gate3_spread_path=GATE3_DIR
        / "spreads"
        / "NZDUSD"
        / "NZDUSD_M15_spread.parquet",
    ),
    InstrumentSpec(
        "USDCAD",
        AssetClass.FX,
        0.00001,
        0.0001,
        100_000.0,
        False,
        8.0,
        gate3_m15_path=GATE3_DIR / "histdata" / "USDCAD" / "USDCAD_M15.parquet",
        gate3_m1_path=GATE3_DIR / "histdata" / "USDCAD" / "USDCAD_M1.parquet",
        gate3_spread_path=GATE3_DIR
        / "spreads"
        / "USDCAD"
        / "USDCAD_M15_spread.parquet",
    ),
    InstrumentSpec(
        "XAUUSD",
        AssetClass.METAL,
        0.001,
        0.01,
        100.0,
        True,
        125.0,
        gate3_m15_path=GATE3_DIR / "histdata" / "XAUUSD" / "XAUUSD_M15.parquet",
        gate3_m1_path=GATE3_DIR / "histdata" / "XAUUSD" / "XAUUSD_M1.parquet",
    ),
    InstrumentSpec(
        "BTCUSD",
        AssetClass.CRYPTO,
        0.01,
        1.0,
        1.0,
        True,
        1260.0,
        gate3_m15_path=GATE3_DIR / "binance" / "BTCUSD" / "BTCUSD_M15.parquet",
    ),
)

M5_UNIVERSE: tuple[InstrumentSpec, ...] = tuple(
    s for s in M15_UNIVERSE if s.gate3_m1_path is not None
)

N_STUDY_TRIALS = (
    (len(M15_UNIVERSE) + len(M5_UNIVERSE)) * len(STRATEGY_KINDS) * len(PARAM_GRID)
)
N_CUMULATIVE_TRIALS = PRIOR_APEX_TRIALS + N_STUDY_TRIALS


@dataclass(frozen=True, slots=True)
class CandidateSignal:
    """One causal setup emitted by PulseScanner._detect_setups on closed bar t."""

    bar_idx: int
    ts_epoch: float
    kind: ScalpingStrategyKind
    side: Side
    atr: float
    spread_price: float
    quote_to_usd: float


@dataclass(frozen=True, slots=True)
class SimTrade:
    """Simulated trade closed under WP-10 / Exness Pro cost assumptions."""

    entry_epoch: float
    exit_epoch: float
    net_r: float
    gross_r: float
    cost_r: float
    min_lot_risk_usd: float
    feasible_at_54: bool
    net_pnl_usd_1pct: float
    net_pnl_usd_minlot: float
    holding_bars: int


def _norm_cdf(x: float) -> float:
    return 0.5 * (1.0 + math.erf(x / math.sqrt(2.0)))


def _norm_ppf(p: float) -> float:
    """Acklam rational approximation to standard normal inverse CDF."""
    p = min(max(p, 1e-12), 1.0 - 1e-12)
    a = (
        -3.969683028665376e01,
        2.209460984245205e02,
        -2.759285104469687e02,
        1.383577518672690e02,
        -3.066479806614716e01,
        2.506628277459239e00,
    )
    b = (
        -5.447609879822406e01,
        1.615858368580409e02,
        -1.556989798598866e02,
        6.680131188771972e01,
        -1.328068155288572e01,
    )
    c = (
        -7.784894002430293e-03,
        -3.223964580411365e-01,
        -2.400758277161838e00,
        -2.549732539343734e00,
        4.374664141464968e00,
        2.938163982698783e00,
    )
    d = (
        7.784695709041462e-03,
        3.224671290700398e-01,
        2.445134137142996e00,
        3.754408661907416e00,
    )
    plow = 0.02425
    phigh = 1.0 - plow
    if p < plow:
        q = math.sqrt(-2.0 * math.log(p))
        num = ((((c[0] * q + c[1]) * q + c[2]) * q + c[3]) * q + c[4]) * q + c[5]
        den = (((d[0] * q + d[1]) * q + d[2]) * q + d[3]) * q + 1.0
        return num / den
    if p <= phigh:
        q = p - 0.5
        r = q * q
        num = (((((a[0] * r + a[1]) * r + a[2]) * r + a[3]) * r + a[4]) * r + a[5]) * q
        den = ((((b[0] * r + b[1]) * r + b[2]) * r + b[3]) * r + b[4]) * r + 1.0
        return num / den
    q = math.sqrt(-2.0 * math.log(1.0 - p))
    num = ((((c[0] * q + c[1]) * q + c[2]) * q + c[3]) * q + c[4]) * q + c[5]
    den = (((d[0] * q + d[1]) * q + d[2]) * q + d[3]) * q + 1.0
    return -(num / den)


def deflated_sharpe_ratio(returns: np.ndarray, *, n_trials: int) -> float:
    """Bailey & Lopez de Prado (2014) Deflated Sharpe Ratio on trade returns."""
    n = len(returns)
    if n < 5:
        return 0.0
    mean = float(np.mean(returns))
    std = float(np.std(returns, ddof=1))
    if std <= 1e-12:
        return 0.0
    sr = mean / std
    z_arr = (returns - mean) / std
    skew = float(np.mean(z_arr**3))
    raw_kurt = float(np.mean(z_arr**4))
    sr_var = 1.0 / max(1, n - 1)
    if n_trials <= 1:
        sr_star = 0.0
    else:
        z1 = _norm_ppf(1.0 - 1.0 / float(n_trials))
        z2 = _norm_ppf(1.0 - 1.0 / (float(n_trials) * math.e))
        sr_star = math.sqrt(sr_var) * (
            (1.0 - EULER_MASCHERONI) * z1 + EULER_MASCHERONI * z2
        )
    denom_inner = 1.0 - skew * sr + ((raw_kurt - 1.0) / 4.0) * (sr**2)
    denom_inner = max(denom_inner, 1e-12)
    z = (sr - sr_star) * math.sqrt(n - 1) / math.sqrt(denom_inner)
    return round(_norm_cdf(z), 6)


def compute_cscv_pbo(config_block_returns: np.ndarray) -> float:
    """CSCV Probability of Backtest Overfitting (Bailey et al. 2017)."""
    n_blocks, n_configs = config_block_returns.shape
    if n_blocks < 4 or n_blocks % 2 != 0 or n_configs < 2:
        return 1.0
    half = n_blocks // 2
    all_idx = set(range(n_blocks))
    underperform = 0
    total = 0
    for is_idx in itertools.combinations(range(n_blocks), half):
        oos_idx = tuple(sorted(all_idx - set(is_idx)))
        is_perf = np.mean(config_block_returns[list(is_idx), :], axis=0)
        oos_perf = np.mean(config_block_returns[list(oos_idx), :], axis=0)
        best_cfg = int(np.argmax(is_perf))
        best_oos = float(oos_perf[best_cfg])
        median_oos = float(np.median(oos_perf))
        if best_oos <= median_oos:
            underperform += 1
        total += 1
    return round(underperform / float(total), 6) if total > 0 else 1.0


def load_series(spec: InstrumentSpec, tf_label: str) -> pd.DataFrame:
    """Load valid post-2022-12-20 OHLC + spread series for one symbol/timeframe."""
    floor_spread = spec.default_spread_points * spec.point_size

    if tf_label == "M15":
        if spec.exness_m15_path is not None and spec.exness_m15_path.exists():
            df = pd.read_parquet(spec.exness_m15_path)
            df["ts"] = pd.to_datetime(df["ts"], utc=True).astype("datetime64[ns, UTC]")
            df = df[df["ts"] >= WINDOW_START].sort_values("ts").reset_index(drop=True)
            sp = df["spread"].astype("float64").clip(lower=spec.point_size)
            return pd.DataFrame(
                {
                    "ts": df["ts"],
                    "open": df["open"].astype("float64"),
                    "high": df["high"].astype("float64"),
                    "low": df["low"].astype("float64"),
                    "close": df["close"].astype("float64"),
                    "volume": df["volume"].astype("float64").fillna(0.0),
                    "spread": sp,
                }
            )
        if spec.gate3_m15_path is None:
            msg = f"Missing M15 data path for {spec.symbol}"
            raise FileNotFoundError(msg)
        df = pd.read_parquet(spec.gate3_m15_path)
        df["ts"] = pd.to_datetime(df["ts"], utc=True).astype("datetime64[ns, UTC]")
        df = df[df["ts"] >= WINDOW_START].sort_values("ts").reset_index(drop=True)
        vol = (
            df["volume"].astype("float64").fillna(0.0)
            if "volume" in df.columns
            else pd.Series(0.0, index=df.index)
        )
        out = pd.DataFrame(
            {
                "ts": df["ts"],
                "open": df["open"].astype("float64"),
                "high": df["high"].astype("float64"),
                "low": df["low"].astype("float64"),
                "close": df["close"].astype("float64"),
                "volume": vol,
            }
        )
        if spec.gate3_spread_path is not None and spec.gate3_spread_path.exists():
            sdf = pd.read_parquet(
                spec.gate3_spread_path, columns=["ts", "spread_median"]
            )
            sdf["ts"] = pd.to_datetime(sdf["ts"], utc=True).astype(
                "datetime64[ns, UTC]"
            )
            sdf = sdf[sdf["ts"] >= WINDOW_START].sort_values("ts")
            out = pd.merge_asof(
                out, sdf, on="ts", direction="backward", tolerance=pd.Timedelta("1h")
            )
            out["spread"] = (
                out["spread_median"].fillna(floor_spread).clip(lower=floor_spread)
            )
            out = out.drop(columns=["spread_median"])
        else:
            out["spread"] = floor_spread
        return out

    if spec.gate3_m1_path is None:
        msg = f"Missing M1 data path for {spec.symbol}"
        raise FileNotFoundError(msg)
    df = pd.read_parquet(
        spec.gate3_m1_path,
        columns=["ts", "open", "high", "low", "close"],
        filters=[("ts", ">=", pd.Timestamp(WINDOW_START))],
    )
    df["ts"] = pd.to_datetime(df["ts"], utc=True).astype("datetime64[ns, UTC]")
    df = df.sort_values("ts").set_index("ts")
    m5 = (
        df.resample("5min", label="left", closed="left")
        .agg({"open": "first", "high": "max", "low": "min", "close": "last"})
        .dropna()
        .reset_index()
    )
    m5["volume"] = 0.0
    if spec.gate3_spread_path is not None and spec.gate3_spread_path.exists():
        sdf = pd.read_parquet(spec.gate3_spread_path, columns=["ts", "spread_median"])
        sdf["ts"] = pd.to_datetime(sdf["ts"], utc=True).astype("datetime64[ns, UTC]")
        sdf = sdf[sdf["ts"] >= WINDOW_START].sort_values("ts")
        m5 = pd.merge_asof(
            m5, sdf, on="ts", direction="backward", tolerance=pd.Timedelta("1h")
        )
        m5["spread"] = m5["spread_median"].fillna(floor_spread).clip(lower=floor_spread)
        m5 = m5.drop(columns=["spread_median"])
    else:
        m5["spread"] = floor_spread
    return m5


def extract_signals(
    df: pd.DataFrame,
    spec: InstrumentSpec,
    tf_label: str,
) -> tuple[
    list[CandidateSignal],
    np.ndarray,
    np.ndarray,
    np.ndarray,
    np.ndarray,
    np.ndarray,
    np.ndarray,
]:
    """Run actual PulseScanner over every closed bar to extract causal signals."""
    scanner = PulseScanner(ScalpingScannerConfig())
    ts_list = [ts.to_pydatetime().replace(tzinfo=UTC) for ts in df["ts"]]
    ts_epochs = np.array([t.timestamp() for t in ts_list], dtype=np.float64)
    opens = df["open"].to_numpy(dtype=np.float64)
    highs = df["high"].to_numpy(dtype=np.float64)
    lows = df["low"].to_numpy(dtype=np.float64)
    closes = df["close"].to_numpy(dtype=np.float64)
    spreads = df["spread"].to_numpy(dtype=np.float64)
    volumes = df["volume"].to_numpy(dtype=np.float64)

    bars = [
        Bar(
            symbol=spec.symbol,
            timeframe=Timeframe.M15,
            timestamp=ts_list[i],
            open=float(opens[i]),
            high=float(highs[i]),
            low=float(lows[i]),
            close=float(closes[i]),
            volume=float(volumes[i]),
        )
        for i in range(len(df))
    ]

    signals: list[CandidateSignal] = []
    win_len = 60
    avg_sp_pts = spec.default_spread_points
    for i in range(win_len, len(bars) - 1):
        win = tuple(bars[i - win_len : i + 1])
        c = float(closes[i])
        sp = float(spreads[i])
        q2u = 1.0 if spec.quote_is_usd else (1.0 / max(c, 1e-9))
        snap = MarketSnapshot(
            symbol=spec.symbol,
            asset_class=spec.asset_class,
            timeframe=Timeframe.M15,
            timestamp=ts_list[i],
            bid=c,
            ask=c + sp,
            point_size=spec.point_size,
            recent_avg_spread_points=avg_sp_pts,
            bars=win,
            contract_size=spec.contract_size,
            pip_size=spec.pip_size,
            commission_per_lot_usd=COMMISSION_PER_LOT_USD,
            expected_slippage_points=SLIPPAGE_POINTS_PER_SIDE,
            quote_to_usd=q2u,
        )
        elig = scanner.evaluate_eligibility(snap)
        if not elig.eligible:
            continue
        setups = scanner._detect_setups(snap, elig.atr, elig.regime)
        for kind, side, _strength, _meta in setups:
            signals.append(
                CandidateSignal(
                    bar_idx=i,
                    ts_epoch=float(ts_epochs[i]),
                    kind=kind,
                    side=side,
                    atr=elig.atr,
                    spread_price=sp,
                    quote_to_usd=q2u,
                )
            )
    return signals, ts_epochs, opens, highs, lows, closes, spreads


def simulate_config(
    signals: list[CandidateSignal],
    *,
    ts_epochs: np.ndarray,
    opens: np.ndarray,
    highs: np.ndarray,
    lows: np.ndarray,
    closes: np.ndarray,
    spreads: np.ndarray,
    spec: InstrumentSpec,
    stop_atr_mult: float,
    target_rr_mult: float,
    max_hold_bars: int,
    start_epoch: float,
    end_epoch: float,
) -> list[SimTrade]:
    """Simulate one (strategy, config) chronologically over [start_epoch, end_epoch]."""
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
            commission_per_lot_usd=COMMISSION_PER_LOT_USD,
            expected_slippage_points=SLIPPAGE_POINTS_PER_SIDE,
            win_prob_estimate=0.36,
            min_net_rr=2.5,
            max_cost_to_reward_ratio=0.35,
        )
        if exp.net_rr < 2.5 or exp.cost_to_reward_ratio > 0.35:
            continue

        mid_open = float(opens[entry_idx])
        rt_cost_price = sp + 2.0 * slip_side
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
        net_r = gross_move / stop_dist
        cost_r = rt_cost_price / stop_dist
        gross_r = net_r + cost_r

        net_pnl_usd_1pct = MAX_RISK_USD * net_r
        net_pnl_usd_minlot = (
            gross_move * spec.contract_size * MIN_LOT * sig.quote_to_usd
        )

        trades.append(
            SimTrade(
                entry_epoch=float(ts_epochs[entry_idx]),
                exit_epoch=float(ts_epochs[exit_idx]),
                net_r=net_r,
                gross_r=gross_r,
                cost_r=cost_r,
                min_lot_risk_usd=min_lot_risk_usd,
                feasible_at_54=feasible,
                net_pnl_usd_1pct=net_pnl_usd_1pct,
                net_pnl_usd_minlot=net_pnl_usd_minlot,
                holding_bars=exit_idx - entry_idx + 1,
            )
        )
        last_exit_idx = exit_idx

    return trades


def summarize_trades(trades: list[SimTrade]) -> dict[str, float]:
    """Compute core performance metrics on a sequence of simulated trades."""
    n = len(trades)
    if n == 0:
        return {
            "trades": 0,
            "win_rate": 0.0,
            "net_expectancy_r": 0.0,
            "gross_expectancy_r": 0.0,
            "avg_cost_r": 0.0,
            "net_expectancy_usd_1pct": 0.0,
            "net_expectancy_usd_minlot": 0.0,
            "profit_factor": 0.0,
            "sharpe_per_trade": 0.0,
            "sharpe_annual": 0.0,
            "max_drawdown_pct": 0.0,
            "min_lot_feasibility_pct": 0.0,
            "median_min_lot_risk_usd": 0.0,
            "min_balance_required_usd": 0.0,
        }
    net_rs = np.array([t.net_r for t in trades], dtype=np.float64)
    gross_rs = np.array([t.gross_r for t in trades], dtype=np.float64)
    cost_rs = np.array([t.cost_r for t in trades], dtype=np.float64)
    risks = np.array([t.min_lot_risk_usd for t in trades], dtype=np.float64)
    feas = np.array(
        [1.0 if t.feasible_at_54 else 0.0 for t in trades], dtype=np.float64
    )
    pnl_1pct = np.array([t.net_pnl_usd_1pct for t in trades], dtype=np.float64)
    pnl_minlot = np.array([t.net_pnl_usd_minlot for t in trades], dtype=np.float64)

    wins = net_rs[net_rs > 0.0]
    losses = net_rs[net_rs < 0.0]
    loss_sum = float(np.sum(np.abs(losses)))
    pf = (
        float(np.sum(wins) / loss_sum)
        if loss_sum > 1e-12
        else (99.0 if len(wins) > 0 else 0.0)
    )

    mean_r = float(np.mean(net_rs))
    std_r = float(np.std(net_rs, ddof=1)) if n > 1 else 0.0
    sr_trade = mean_r / std_r if std_r > 1e-12 else 0.0
    span_years = max(
        (trades[-1].exit_epoch - trades[0].entry_epoch) / (365.25 * 86400.0), 0.25
    )
    trades_per_year = n / span_years
    sr_annual = sr_trade * math.sqrt(trades_per_year)

    equity = ACCOUNT_BALANCE_USD
    peak = equity
    max_dd = 0.0
    for r in net_rs:
        equity *= max(1.0 + RISK_FRACTION * float(r), 0.001)
        peak = max(peak, equity)
        max_dd = max(max_dd, (peak - equity) / peak)

    med_risk = float(np.median(risks))
    return {
        "trades": n,
        "win_rate": round(float(len(wins)) / float(n), 4),
        "net_expectancy_r": round(mean_r, 5),
        "gross_expectancy_r": round(float(np.mean(gross_rs)), 5),
        "avg_cost_r": round(float(np.mean(cost_rs)), 5),
        "net_expectancy_usd_1pct": round(float(np.mean(pnl_1pct)), 5),
        "net_expectancy_usd_minlot": round(float(np.mean(pnl_minlot)), 5),
        "profit_factor": round(min(pf, 99.0), 4),
        "sharpe_per_trade": round(sr_trade, 4),
        "sharpe_annual": round(sr_annual, 4),
        "max_drawdown_pct": round(max_dd * 100.0, 2),
        "min_lot_feasibility_pct": round(float(np.mean(feas)) * 100.0, 2),
        "median_min_lot_risk_usd": round(med_risk, 4),
        "min_balance_required_usd": round(med_risk / RISK_FRACTION, 2),
    }


def evaluate_symbol_timeframe(
    args: tuple[InstrumentSpec, str],
) -> list[dict[str, Any]]:
    """Run full 4-fold walk-forward + CSCV PBO for all 5 detectors on one symbol/tf."""
    spec, tf_label = args
    t0 = time.time()
    df = load_series(spec, tf_label)
    signals, ts_epochs, opens, highs, lows, closes, spreads = extract_signals(
        df, spec, tf_label
    )
    max_hold = 96 if tf_label == "M15" else 288
    series_start = float(ts_epochs[0])
    series_end = float(ts_epochs[-1])

    by_kind: dict[ScalpingStrategyKind, list[CandidateSignal]] = {
        k: [] for k in STRATEGY_KINDS
    }
    for s in signals:
        by_kind[s.kind].append(s)

    results: list[dict[str, Any]] = []
    n_blocks = 8
    block_edges = np.linspace(series_start, series_end + 1.0, n_blocks + 1)

    for kind in STRATEGY_KINDS:
        k_sigs = by_kind[kind]
        strategy_id = f"SCALP_{kind.value}_{tf_label}"

        block_matrix = np.zeros((n_blocks, len(PARAM_GRID)), dtype=np.float64)
        for cfg_idx, (stop_m, rr_m) in enumerate(PARAM_GRID):
            all_cfg_trades = simulate_config(
                k_sigs,
                ts_epochs=ts_epochs,
                opens=opens,
                highs=highs,
                lows=lows,
                closes=closes,
                spreads=spreads,
                spec=spec,
                stop_atr_mult=stop_m,
                target_rr_mult=rr_m,
                max_hold_bars=max_hold,
                start_epoch=series_start,
                end_epoch=series_end,
            )
            for b in range(n_blocks):
                b_rs = [
                    t.net_r
                    for t in all_cfg_trades
                    if block_edges[b] <= t.entry_epoch < block_edges[b + 1]
                ]
                block_matrix[b, cfg_idx] = float(np.mean(b_rs)) if b_rs else 0.0

        pbo = compute_cscv_pbo(block_matrix)

        oos_all: list[SimTrade] = []
        fold_details: list[dict[str, Any]] = []
        for fold_name, is_s, is_e, oos_s, oos_e in FOLDS:
            best_cfg = (1.2, 2.8)
            best_score = -1e9
            best_is_n = 0
            fallback_cfg = (1.2, 2.8)
            fallback_score = -1e9
            for stop_m, rr_m in PARAM_GRID:
                is_trades = simulate_config(
                    k_sigs,
                    ts_epochs=ts_epochs,
                    opens=opens,
                    highs=highs,
                    lows=lows,
                    closes=closes,
                    spreads=spreads,
                    spec=spec,
                    stop_atr_mult=stop_m,
                    target_rr_mult=rr_m,
                    max_hold_bars=max_hold,
                    start_epoch=is_s.timestamp(),
                    end_epoch=is_e.timestamp(),
                )
                m = summarize_trades(is_trades)
                sc = float(m["sharpe_per_trade"])
                if m["trades"] >= 15 and sc > best_score:
                    best_score = sc
                    best_cfg = (stop_m, rr_m)
                    best_is_n = int(m["trades"])
                if m["trades"] > 0 and sc > fallback_score:
                    fallback_score = sc
                    fallback_cfg = (stop_m, rr_m)

            chosen = best_cfg if best_is_n >= 15 else fallback_cfg
            oos_trades = simulate_config(
                k_sigs,
                ts_epochs=ts_epochs,
                opens=opens,
                highs=highs,
                lows=lows,
                closes=closes,
                spreads=spreads,
                spec=spec,
                stop_atr_mult=chosen[0],
                target_rr_mult=chosen[1],
                max_hold_bars=max_hold,
                start_epoch=oos_s.timestamp(),
                end_epoch=oos_e.timestamp(),
            )
            oos_all.extend(oos_trades)
            fold_m = summarize_trades(oos_trades)
            fold_details.append(
                {
                    "fold": fold_name,
                    "selected_stop_atr": chosen[0],
                    "selected_target_rr": chosen[1],
                    "oos_trades": fold_m["trades"],
                    "oos_net_expectancy_r": fold_m["net_expectancy_r"],
                    "oos_sharpe_per_trade": fold_m["sharpe_per_trade"],
                }
            )

        agg = summarize_trades(oos_all)
        oos_returns = np.array(
            [RISK_FRACTION * t.net_r for t in oos_all], dtype=np.float64
        )
        dsr_study = deflated_sharpe_ratio(oos_returns, n_trials=N_STUDY_TRIALS)
        dsr_cum = deflated_sharpe_ratio(oos_returns, n_trials=N_CUMULATIVE_TRIALS)

        passes = (
            agg["trades"] >= 30
            and agg["net_expectancy_r"] > 0.0
            and agg["net_expectancy_usd_1pct"] > 0.0
            and agg["profit_factor"] > 1.0
            and dsr_cum >= 0.95
            and pbo < 0.50
            and agg["min_lot_feasibility_pct"] >= 50.0
        )

        results.append(
            {
                "strategy_id": strategy_id,
                "strategy_kind": kind.value,
                "symbol": spec.symbol,
                "timeframe": tf_label,
                "asset_class": spec.asset_class.value,
                "bars_evaluated": len(df),
                "raw_signals": len(k_sigs),
                "oos_trades": int(agg["trades"]),
                "oos_win_rate": agg["win_rate"],
                "oos_net_expectancy_r": agg["net_expectancy_r"],
                "oos_gross_expectancy_r": agg["gross_expectancy_r"],
                "oos_avg_cost_r": agg["avg_cost_r"],
                "oos_net_expectancy_usd": agg["net_expectancy_usd_1pct"],
                "oos_net_expectancy_usd_minlot": agg["net_expectancy_usd_minlot"],
                "oos_profit_factor": agg["profit_factor"],
                "oos_sharpe_per_trade": agg["sharpe_per_trade"],
                "oos_sharpe_annual": agg["sharpe_annual"],
                "oos_max_drawdown_pct": agg["max_drawdown_pct"],
                "dsr_study": dsr_study,
                "dsr_cumulative": dsr_cum,
                "n_trials_study": N_STUDY_TRIALS,
                "n_trials_cumulative": N_CUMULATIVE_TRIALS,
                "pbo": pbo,
                "min_lot_feasibility_pct": agg["min_lot_feasibility_pct"],
                "median_min_lot_risk_usd": agg["median_min_lot_risk_usd"],
                "min_balance_required_usd": agg["min_balance_required_usd"],
                "passes_all_criteria": passes,
                "folds": fold_details,
                "elapsed_sec": round(time.time() - t0, 2),
            }
        )
    return results


def evaluate_intraday_swing_feasibility() -> list[dict[str, Any]]:
    """Check min-lot feasibility at $54.31 Pro (and Cent) for intraday & swing books."""
    specs: dict[str, tuple[float, float, bool]] = {
        "EURUSD": (0.00001, 100_000.0, True),
        "GBPUSD": (0.00001, 100_000.0, True),
        "USDCHF": (0.00001, 100_000.0, False),
        "USDJPY": (0.001, 100_000.0, False),
        "NZDJPY": (0.001, 100_000.0, False),
        "XAUUSD": (0.001, 100.0, True),
        "BTCUSD": (0.01, 1.0, True),
        "WTI": (0.001, 1000.0, True),
        "BRENT": (0.001, 1000.0, True),
    }
    rows: list[dict[str, Any]] = []
    for path in sorted(EXNESS_DIR.glob("*/*.parquet")):
        sym, tf = path.stem.split("_", 1)
        if sym not in specs:
            continue
        pt, contract, quote_is_usd = specs[sym]
        df = pd.read_parquet(path)
        df["ts"] = pd.to_datetime(df["ts"], utc=True).astype("datetime64[ns, UTC]")
        df = df[df["ts"] >= WINDOW_START].sort_values("ts").reset_index(drop=True)
        if len(df) < 30:
            continue
        prev_c = df["close"].shift(1)
        tr = pd.concat(
            [
                df["high"] - df["low"],
                (df["high"] - prev_c).abs(),
                (df["low"] - prev_c).abs(),
            ],
            axis=1,
        ).max(axis=1)
        atr14 = tr.rolling(14).mean().dropna()
        aligned = df.loc[atr14.index]
        q2u = (
            np.ones(len(aligned), dtype=np.float64)
            if quote_is_usd
            else 1.0 / np.maximum(aligned["close"].to_numpy(dtype=np.float64), 1e-9)
        )
        if sym == "NZDJPY":
            q2u = np.full(len(aligned), 1.0 / 150.0, dtype=np.float64)
        sp = aligned["spread"].to_numpy(dtype=np.float64)
        rt_cost = sp + 2.0 * SLIPPAGE_POINTS_PER_SIDE * pt
        for stop_mult in (1.2, 1.5):
            risk_usd = (
                (atr14.to_numpy(dtype=np.float64) * stop_mult + rt_cost)
                * contract
                * MIN_LOT
                * q2u
            )
            med_risk = float(np.median(risk_usd))
            feas_pro = float(np.mean(risk_usd <= MAX_RISK_USD) * 100.0)
            feas_cent = float(np.mean((risk_usd / 100.0) <= MAX_RISK_USD) * 100.0)
            rows.append(
                {
                    "symbol": sym,
                    "timeframe": tf,
                    "horizon": "SCALP_OR_INTRADAY" if tf in ("M15", "H1") else "SWING",
                    "stop_atr_mult": stop_mult,
                    "bars": len(aligned),
                    "median_atr": round(float(np.median(atr14)), 6),
                    "median_min_lot_risk_pro_usd": round(med_risk, 4),
                    "feasible_at_54_pro_pct": round(feas_pro, 2),
                    "min_balance_pro_usd": round(med_risk / RISK_FRACTION, 2),
                    "feasible_at_54_cent_pct": round(feas_cent, 2),
                }
            )
    return rows


def sha256_file(path: Path) -> str:
    """Compute hex SHA-256 digest of a file."""
    return hashlib.sha256(path.read_bytes()).hexdigest()


def build_evidence_registry(
    all_rows: list[dict[str, Any]],
    results_sha256: str,
) -> dict[str, Any]:
    """Build versioned, self-hashed evidence registry JSON."""
    approved = [r for r in all_rows if r["passes_all_criteria"]]
    entries = [
        {
            "strategy_id": r["strategy_id"],
            "symbol": r["symbol"],
            "timeframe": r["timeframe"],
            "oos_trades": r["oos_trades"],
            "oos_win_rate": r["oos_win_rate"],
            "oos_profit_factor": r["oos_profit_factor"],
            "deflated_sharpe_ratio": r["dsr_cumulative"],
            "dsr_study": r["dsr_study"],
            "pbo": r["pbo"],
            "net_expectancy_r": r["oos_net_expectancy_r"],
            "net_expectancy_usd": r["oos_net_expectancy_usd"],
            "min_lot_feasibility_pct": r["min_lot_feasibility_pct"],
            "min_oos_trades": 30,
            "min_dsr": 0.95,
        }
        for r in approved
    ]
    payload: dict[str, Any] = {
        "schema_version": "1.0.0",
        "generated_at_utc": datetime.now(UTC).isoformat(timespec="seconds"),
        "preregistration_path": "research/scalping/PREREGISTRATION.md",
        "results_path": "research/scalping/results/walkforward_results.json",
        "results_sha256": results_sha256,
        "account_reference_usd": ACCOUNT_BALANCE_USD,
        "n_trials_study": N_STUDY_TRIALS,
        "n_trials_cumulative": N_CUMULATIVE_TRIALS,
        "pass_criteria": {
            "min_oos_trades": 30,
            "min_net_expectancy_r": 0.0,
            "min_net_expectancy_usd": 0.0,
            "min_profit_factor": 1.0,
            "min_dsr_cumulative": 0.95,
            "max_pbo": 0.50,
            "min_lot_feasibility_pct": 50.0,
        },
        "total_pairs_evaluated": len(all_rows),
        "approved_pairs_count": len(entries),
        "approved_evidence": entries,
    }
    canonical = json.dumps(payload, sort_keys=True, separators=(",", ":")).encode(
        "utf-8"
    )
    payload["registry_sha256"] = hashlib.sha256(canonical).hexdigest()
    return payload


def write_results_markdown(
    all_rows: list[dict[str, Any]],
    feas_rows: list[dict[str, Any]],
) -> str:
    """Render concise human-readable RESULTS.md summary."""
    passed = [r for r in all_rows if r["passes_all_criteria"]]
    pos_ev = [
        r for r in all_rows if r["oos_net_expectancy_r"] > 0 and r["oos_trades"] >= 30
    ]
    verdict = (
        f"PASS ({len(passed)} pairs approved)"
        if passed
        else "NO TRADE -- ZERO PAIRS PASSED PRE-REGISTERED CRITERIA"
    )
    lines = [
        "# Scalping Walk-Forward Edge Test Results",
        "",
        f"- **Generated (UTC):** {datetime.now(UTC).isoformat(timespec='seconds')}",
        f"- **Verdict:** **{verdict}**",
        f"- **Pairs evaluated:** {len(all_rows)} "
        f"({len(M15_UNIVERSE)} M15 x 5 + {len(M5_UNIVERSE)} M5 x 5)",
        f"- **Trials counted:** {N_STUDY_TRIALS} study trials; "
        f"{N_CUMULATIVE_TRIALS:,} cumulative APEX trials",
        f"- **Pairs with OOS trades >= 30 and net expectancy > 0:** "
        f"{len(pos_ev)} / {len(all_rows)}",
        f"- **Pairs passing ALL pre-registered criteria:** "
        f"**{len(passed)} / {len(all_rows)}**",
        "",
        "## Top 15 Pairs by OOS Net Expectancy (R)",
        "",
        "| Strategy | Symbol | TF | OOS Trades | Net Exp (R) | Net Exp ($) | PF | "
        "Sharpe (Ann) | Max DD% | DSR (Study) | DSR (Cum) | PBO | $54 Feas% | Pass |",
        "|---|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---|",
    ]
    top = sorted(
        all_rows,
        key=lambda r: (r["oos_trades"] >= 30, r["oos_net_expectancy_r"]),
        reverse=True,
    )[:15]
    for r in top:
        status = "PASS" if r["passes_all_criteria"] else "FAIL"
        usd_str = f"${r['oos_net_expectancy_usd']:+.4f}"
        lines.append(
            f"| {r['strategy_id']} | {r['symbol']} | {r['timeframe']} | "
            f"{r['oos_trades']} | {r['oos_net_expectancy_r']:+.4f} | {usd_str} | "
            f"{r['oos_profit_factor']:.2f} | {r['oos_sharpe_annual']:+.2f} | "
            f"{r['oos_max_drawdown_pct']:.1f}% | {r['dsr_study']:.4f} | "
            f"{r['dsr_cumulative']:.4f} | {r['pbo']:.2f} | "
            f"{r['min_lot_feasibility_pct']:.1f}% | {status} |"
        )

    lines.extend(
        [
            "",
            "## Strategy-Level Aggregates (Across All Symbols)",
            "",
            "| Strategy | TF | Pairs | Total OOS Trades | Mean Net Exp (R) | "
            "Best DSR (Cum) | Mean PBO | Mean $54 Feas% | Passed |",
            "|---|---|---:|---:|---:|---:|---:|---:|---:|",
        ]
    )
    for tf in ("M15", "M5"):
        for kind in STRATEGY_KINDS:
            sid = f"SCALP_{kind.value}_{tf}"
            sub = [r for r in all_rows if r["strategy_id"] == sid]
            if not sub:
                continue
            tot_tr = sum(r["oos_trades"] for r in sub)
            mean_r = float(np.mean([r["oos_net_expectancy_r"] for r in sub]))
            best_dsr = max(r["dsr_cumulative"] for r in sub)
            mean_pbo = float(np.mean([r["pbo"] for r in sub]))
            mean_feas = float(np.mean([r["min_lot_feasibility_pct"] for r in sub]))
            n_pass = sum(1 for r in sub if r["passes_all_criteria"])
            lines.append(
                f"| {sid} | {tf} | {len(sub)} | {tot_tr} | {mean_r:+.4f} | "
                f"{best_dsr:.4f} | {mean_pbo:.2f} | {mean_feas:.1f}% | {n_pass} |"
            )

    lines.extend(
        [
            "",
            "## Existing Intraday & Swing Min-Lot Feasibility at $54.31 Exness Pro "
            "(1.2x ATR Stop)",
            "",
            "| Symbol | TF | Horizon | Med ATR | Med 0.01-Lot Risk (Pro) | "
            "$54 Pro Feas% | Min Balance (Pro) | $54 Cent Feas% |",
            "|---|---|---|---:|---:|---:|---:|---:|",
        ]
    )
    for fr in [x for x in feas_rows if x["stop_atr_mult"] == 1.2]:
        risk_s = f"${fr['median_min_lot_risk_pro_usd']:.2f}"
        bal_s = f"${fr['min_balance_pro_usd']:.0f}"
        lines.append(
            f"| {fr['symbol']} | {fr['timeframe']} | {fr['horizon']} | "
            f"{fr['median_atr']:.5f} | {risk_s} | "
            f"{fr['feasible_at_54_pro_pct']:.1f}% | {bal_s} | "
            f"{fr['feasible_at_54_cent_pct']:.1f}% |"
        )

    return "\n".join(lines) + "\n"


def main() -> None:
    """Execute pre-registered walk-forward study and write hashed artifacts."""
    t_start = time.time()
    RESULTS_DIR.mkdir(parents=True, exist_ok=True)

    jobs: list[tuple[InstrumentSpec, str]] = [(s, "M15") for s in M15_UNIVERSE] + [
        (s, "M5") for s in M5_UNIVERSE
    ]

    all_rows: list[dict[str, Any]] = []
    with ProcessPoolExecutor(max_workers=8) as pool:
        for batch in pool.map(evaluate_symbol_timeframe, jobs):
            all_rows.extend(batch)

    all_rows.sort(key=lambda r: (r["timeframe"], r["strategy_id"], r["symbol"]))
    feas_rows = evaluate_intraday_swing_feasibility()

    wf_json_path = RESULTS_DIR / "walkforward_results.json"
    wf_payload = {
        "generated_at_utc": datetime.now(UTC).isoformat(timespec="seconds"),
        "account_balance_usd": ACCOUNT_BALANCE_USD,
        "risk_fraction": RISK_FRACTION,
        "max_risk_usd": MAX_RISK_USD,
        "min_lot": MIN_LOT,
        "commission_per_lot_usd": COMMISSION_PER_LOT_USD,
        "slippage_points_per_side": SLIPPAGE_POINTS_PER_SIDE,
        "n_trials_study": N_STUDY_TRIALS,
        "n_trials_cumulative": N_CUMULATIVE_TRIALS,
        "elapsed_total_sec": round(time.time() - t_start, 2),
        "results": all_rows,
    }
    wf_json_path.write_text(
        json.dumps(wf_payload, indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )

    csv_path = RESULTS_DIR / "summary_table.csv"
    csv_cols = [
        "strategy_id",
        "symbol",
        "timeframe",
        "asset_class",
        "oos_trades",
        "oos_win_rate",
        "oos_net_expectancy_r",
        "oos_gross_expectancy_r",
        "oos_avg_cost_r",
        "oos_net_expectancy_usd",
        "oos_net_expectancy_usd_minlot",
        "oos_profit_factor",
        "oos_sharpe_per_trade",
        "oos_sharpe_annual",
        "oos_max_drawdown_pct",
        "dsr_study",
        "dsr_cumulative",
        "n_trials_study",
        "n_trials_cumulative",
        "pbo",
        "min_lot_feasibility_pct",
        "median_min_lot_risk_usd",
        "min_balance_required_usd",
        "passes_all_criteria",
    ]
    with csv_path.open("w", newline="", encoding="utf-8") as fh:
        writer = csv.DictWriter(fh, fieldnames=csv_cols)
        writer.writeheader()
        for row in all_rows:
            writer.writerow({k: row[k] for k in csv_cols})

    feas_path = RESULTS_DIR / "intraday_swing_feasibility.json"
    feas_path.write_text(
        json.dumps(feas_rows, indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )

    md_path = RESULTS_DIR / "RESULTS.md"
    md_path.write_text(write_results_markdown(all_rows, feas_rows), encoding="utf-8")

    wf_hash = sha256_file(wf_json_path)
    registry = build_evidence_registry(all_rows, wf_hash)
    REGISTRY_PATH.write_text(
        json.dumps(registry, indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )

    sums_path = RESULTS_DIR / "SHA256SUMS.txt"
    hash_targets = [wf_json_path, csv_path, feas_path, md_path, REGISTRY_PATH]
    sums_lines = [
        f"{sha256_file(p)}  {p.relative_to(REPO_ROOT).as_posix()}" for p in hash_targets
    ]
    sums_path.write_text("\n".join(sums_lines) + "\n", encoding="utf-8")

    passed = [r for r in all_rows if r["passes_all_criteria"]]
    print(
        f"DONE in {time.time() - t_start:.1f}s | pairs={len(all_rows)} "
        f"| passed={len(passed)} | registry_sha256={registry['registry_sha256'][:16]}"
    )


if __name__ == "__main__":
    main()
