"""Project APEX Gate 3B — FX Crosses Discovery Runner (APEX-G3B-FXX).

Runs rolling walk-forward across all 8 Exness-offered FX crosses,
side by side on Exness Standard and Exness Standard Cent,
across Swing (D1, H4) and Intraday (H1, M15) horizons.
"""

from __future__ import annotations

import os

import argparse
import concurrent.futures
import json
import math
import time
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

from apexbt import (
    BacktestConfig,
    BacktestEngine,
    BuyAndHoldStrategy,
    CostConfig,
    ResearchOverrides,
    RiskConfig,
    SwapRateConfig,
    T01TSMOMStrategy,
    T03HistoricalMeanStrategy,
    deflated_sharpe_ratio,
    load_ohlc_parquet,
    load_profile,
    resolve_parquet_path,
)
from apexbt.types import BacktestResult

from strategies import (
    FxxBollingerStrategy,
    FxxCarryTiltStrategy,
    FxxMACrossStrategy,
    FxxR09ZScoreStrategy,
    FxxROCTrendStrategy,
    FxxSessionBreakoutStrategy,
    FxxT01Strategy,
    FxxT02Strategy,
    FxxT09DonchianStrategy,
    FxxVolSqueezeStrategy,
    WarmupGatedStrategy,
)

OUT_DIR = Path(__file__).resolve().parent
PROFILES_DIR = Path(
    os.environ.get(
        "APEX_PROFILES_DIR",
        Path(__file__).resolve().parents[3] / "research" / "brokers" / "profiles",
    )
)

CROSSES = [
    "EURGBP",
    "GBPJPY",
    "EURJPY",
    "AUDJPY",
    "AUDCAD",
    "GBPCHF",
    "CHFJPY",
    "NZDJPY",
]
CONV_MAP = {
    "EURGBP": "GBPUSD",
    "GBPJPY": "USDJPY",
    "EURJPY": "USDJPY",
    "AUDJPY": "USDJPY",
    "AUDCAD": "USDCAD",
    "GBPCHF": "USDCHF",
    "CHFJPY": "USDJPY",
    "NZDJPY": "USDJPY",
}
PROFILES = {
    "exness-standard": PROFILES_DIR / "exness-standard.json",
    "exness-standard-cent": PROFILES_DIR / "exness-standard-cent.json",
}
BARS_PER_YEAR = {
    "D1": 252.0,
    "H4": 252.0 * 6.0,
    "H1": 252.0 * 24.0,
    "M15": 252.0 * 96.0,
}
COST_STRESS_MULTS = (1.0, 1.5, 2.0, 2.5)
HOLDOUT_START = pd.Timestamp("2025-01-01T00:00:00Z")


def get_dev_and_folds(tf: str) -> tuple[str, str, list[tuple[str, str, str, str]], int]:
    """Return (dev_start, oos_global_start, [(is_s, is_e, oos_s, oos_e), ...], warmup_bars)."""
    if tf in ("D1", "H4"):
        folds = [
            ("2009-01-01", "2013-01-01", "2013-01-01", "2015-01-01"),
            ("2011-01-01", "2015-01-01", "2015-01-01", "2017-01-01"),
            ("2013-01-01", "2017-01-01", "2017-01-01", "2019-01-01"),
            ("2015-01-01", "2019-01-01", "2019-01-01", "2021-01-01"),
            ("2017-01-01", "2021-01-01", "2021-01-01", "2023-01-01"),
            ("2019-01-01", "2023-01-01", "2023-01-01", "2025-01-01"),
        ]
        return "2009-01-01", "2013-01-01", folds, (300 if tf == "D1" else 350)
    if tf == "H1":
        folds = [
            ("2015-01-01", "2017-01-01", "2017-01-01", "2019-01-01"),
            ("2017-01-01", "2019-01-01", "2019-01-01", "2021-01-01"),
            ("2019-01-01", "2021-01-01", "2021-01-01", "2023-01-01"),
            ("2021-01-01", "2023-01-01", "2023-01-01", "2025-01-01"),
        ]
        return "2015-01-01", "2017-01-01", folds, 400
    # M15
    folds = [
        ("2020-01-01", "2022-01-01", "2022-01-01", "2023-01-01"),
        ("2021-01-01", "2023-01-01", "2023-01-01", "2024-01-01"),
        ("2022-01-01", "2024-01-01", "2024-01-01", "2025-01-01"),
    ]
    return "2020-01-01", "2022-01-01", folds, 400


def build_grid(
    tf: str, carry_dates: np.ndarray, carry_diffs: np.ndarray
) -> list[dict[str, Any]]:
    """Pre-declared strategy grid matching PLAN.md exactly."""
    grid: list[dict[str, Any]] = []
    if tf in ("D1", "H4"):
        s_mult = 1.5
        for lb in (60, 120):
            for ex in ("atr_trail", "fixed_2p5r"):
                grid.append(
                    {
                        "id": f"T01_lb{lb}_{ex}",
                        "family": "T01_TSMOM",
                        "reopened": False,
                        "cls": FxxT01Strategy,
                        "kw": {
                            "lookback": lb,
                            "rebalance": 10,
                            "exit_mode": ex,
                            "stop_atr_mult": s_mult,
                        },
                    }
                )
        grid.append(
            {
                "id": "T01_lb252_atr_trail",
                "family": "T01_TSMOM",
                "reopened": False,
                "cls": FxxT01Strategy,
                "kw": {
                    "lookback": 252,
                    "rebalance": 10,
                    "exit_mode": "atr_trail",
                    "stop_atr_mult": s_mult,
                },
            }
        )

        for ex in ("atr_trail", "fixed_2p5r"):
            grid.append(
                {
                    "id": f"T02_blend_{ex}",
                    "family": "T02_MULTI_TREND",
                    "reopened": False,
                    "cls": FxxT02Strategy,
                    "kw": {
                        "lbs": (21, 63, 252),
                        "rebalance": 10,
                        "exit_mode": ex,
                        "stop_atr_mult": s_mult,
                    },
                }
            )

        for n in (20, 40, 55):
            grid.append(
                {
                    "id": f"T09_n{n}_channel",
                    "family": "T09_DONCHIAN",
                    "reopened": False,
                    "cls": FxxT09DonchianStrategy,
                    "kw": {
                        "entry_n": n,
                        "exit_mode": "channel_exit",
                        "stop_atr_mult": s_mult,
                    },
                }
            )
        for ex in ("atr_trail", "fixed_2p5r"):
            grid.append(
                {
                    "id": f"T09_n20_{ex}",
                    "family": "T09_DONCHIAN",
                    "reopened": False,
                    "cls": FxxT09DonchianStrategy,
                    "kw": {"entry_n": 20, "exit_mode": ex, "stop_atr_mult": s_mult},
                }
            )

        for w in (20, 40):
            for ex in ("time_stop", "fixed_2p5r"):
                grid.append(
                    {
                        "id": f"R09_w{w}_{ex}",
                        "family": "R09_ZSCORE_REV",
                        "reopened": False,
                        "cls": FxxR09ZScoreStrategy,
                        "kw": {
                            "window": w,
                            "z_entry": 2.0,
                            "exit_mode": ex,
                            "max_hold": 10,
                            "stop_atr_mult": s_mult,
                        },
                    }
                )

        for ex in ("channel_exit", "fixed_2p5r"):
            grid.append(
                {
                    "id": f"BB_w20_{ex}",
                    "family": "BOLLINGER_REV",
                    "reopened": False,
                    "cls": FxxBollingerStrategy,
                    "kw": {
                        "window": 20,
                        "k": 2.0,
                        "exit_mode": ex,
                        "stop_atr_mult": s_mult,
                    },
                }
            )

        for ex in ("channel_exit", "fixed_2p5r"):
            grid.append(
                {
                    "id": f"CARRY_n20_{ex}",
                    "family": "CARRY_TILT",
                    "reopened": False,
                    "cls": FxxCarryTiltStrategy,
                    "kw": {
                        "carry_dates_ord": carry_dates,
                        "carry_diffs": carry_diffs,
                        "entry_n": 20,
                        "exit_mode": ex,
                        "stop_atr_mult": s_mult,
                    },
                }
            )

        for ex in ("atr_trail", "fixed_2p5r"):
            grid.append(
                {
                    "id": f"SQZ_p60_{ex}",
                    "family": "VOL_SQUEEZE",
                    "reopened": True,
                    "cls": FxxVolSqueezeStrategy,
                    "kw": {
                        "pct_win": 60,
                        "bo_n": 10,
                        "exit_mode": ex,
                        "stop_atr_mult": s_mult,
                    },
                }
            )

        for f, s in ((10, 30), (20, 60)):
            for ex in ("atr_trail", "fixed_2p5r"):
                grid.append(
                    {
                        "id": f"MA_{f}_{s}_{ex}",
                        "family": "MA_CROSS",
                        "reopened": True,
                        "cls": FxxMACrossStrategy,
                        "kw": {
                            "fast": f,
                            "slow": s,
                            "exit_mode": ex,
                            "stop_atr_mult": s_mult,
                        },
                    }
                )

        for ex in ("atr_trail", "fixed_2p5r"):
            grid.append(
                {
                    "id": f"ROC_20_100_{ex}",
                    "family": "ROC_TREND",
                    "reopened": True,
                    "cls": FxxROCTrendStrategy,
                    "kw": {
                        "roc_n": 20,
                        "sma_n": 100,
                        "rebalance": 5,
                        "exit_mode": ex,
                        "stop_atr_mult": s_mult,
                    },
                }
            )

    elif tf == "H1":
        s_mult = 1.2
        for lb in (120, 240):
            for ex in ("atr_trail", "fixed_2p5r"):
                grid.append(
                    {
                        "id": f"T01_lb{lb}_{ex}",
                        "family": "T01_TSMOM",
                        "reopened": False,
                        "cls": FxxT01Strategy,
                        "kw": {
                            "lookback": lb,
                            "rebalance": 12,
                            "exit_mode": ex,
                            "stop_atr_mult": s_mult,
                        },
                    }
                )
        for ex in ("atr_trail", "fixed_2p5r"):
            grid.append(
                {
                    "id": f"T02_blend_{ex}",
                    "family": "T02_MULTI_TREND",
                    "reopened": False,
                    "cls": FxxT02Strategy,
                    "kw": {
                        "lbs": (24, 120, 360),
                        "rebalance": 12,
                        "exit_mode": ex,
                        "stop_atr_mult": s_mult,
                    },
                }
            )
        for n in (20, 40, 55):
            grid.append(
                {
                    "id": f"T09_n{n}_channel",
                    "family": "T09_DONCHIAN",
                    "reopened": False,
                    "cls": FxxT09DonchianStrategy,
                    "kw": {
                        "entry_n": n,
                        "exit_mode": "channel_exit",
                        "stop_atr_mult": s_mult,
                    },
                }
            )
        for ex in ("atr_trail", "fixed_2p5r"):
            grid.append(
                {
                    "id": f"T09_n20_{ex}",
                    "family": "T09_DONCHIAN",
                    "reopened": False,
                    "cls": FxxT09DonchianStrategy,
                    "kw": {"entry_n": 20, "exit_mode": ex, "stop_atr_mult": s_mult},
                }
            )
        for w in (20, 40):
            for ex in ("time_stop", "fixed_2p5r"):
                grid.append(
                    {
                        "id": f"R09_w{w}_{ex}",
                        "family": "R09_ZSCORE_REV",
                        "reopened": False,
                        "cls": FxxR09ZScoreStrategy,
                        "kw": {
                            "window": w,
                            "z_entry": 2.0,
                            "exit_mode": ex,
                            "max_hold": 12,
                            "stop_atr_mult": s_mult,
                        },
                    }
                )
        for ex in ("channel_exit", "fixed_2p5r"):
            grid.append(
                {
                    "id": f"BB_w20_{ex}",
                    "family": "BOLLINGER_REV",
                    "reopened": False,
                    "cls": FxxBollingerStrategy,
                    "kw": {
                        "window": 20,
                        "k": 2.0,
                        "exit_mode": ex,
                        "stop_atr_mult": s_mult,
                    },
                }
            )
        for sess in ("london_open", "ny_open"):
            for ex in ("time_stop", "fixed_2p5r"):
                grid.append(
                    {
                        "id": f"SESS_{sess}_{ex}",
                        "family": "SESSION_BO",
                        "reopened": True,
                        "cls": FxxSessionBreakoutStrategy,
                        "kw": {
                            "session": sess,
                            "exit_mode": ex,
                            "stop_atr_mult": s_mult,
                        },
                    }
                )
        for ex in ("atr_trail", "fixed_2p5r"):
            grid.append(
                {
                    "id": f"SQZ_p60_{ex}",
                    "family": "VOL_SQUEEZE",
                    "reopened": True,
                    "cls": FxxVolSqueezeStrategy,
                    "kw": {
                        "pct_win": 60,
                        "bo_n": 10,
                        "exit_mode": ex,
                        "stop_atr_mult": s_mult,
                    },
                }
            )
        for f, s in ((10, 30), (20, 60)):
            for ex in ("atr_trail", "fixed_2p5r"):
                grid.append(
                    {
                        "id": f"MA_{f}_{s}_{ex}",
                        "family": "MA_CROSS",
                        "reopened": True,
                        "cls": FxxMACrossStrategy,
                        "kw": {
                            "fast": f,
                            "slow": s,
                            "exit_mode": ex,
                            "stop_atr_mult": s_mult,
                        },
                    }
                )
        for ex in ("atr_trail", "fixed_2p5r"):
            grid.append(
                {
                    "id": f"ROC_20_100_{ex}",
                    "family": "ROC_TREND",
                    "reopened": True,
                    "cls": FxxROCTrendStrategy,
                    "kw": {
                        "roc_n": 20,
                        "sma_n": 100,
                        "rebalance": 6,
                        "exit_mode": ex,
                        "stop_atr_mult": s_mult,
                    },
                }
            )

    else:  # M15
        s_mult = 1.2
        for n in (20, 40):
            grid.append(
                {
                    "id": f"T09_n{n}_channel",
                    "family": "T09_DONCHIAN",
                    "reopened": False,
                    "cls": FxxT09DonchianStrategy,
                    "kw": {
                        "entry_n": n,
                        "exit_mode": "channel_exit",
                        "stop_atr_mult": s_mult,
                    },
                }
            )
        for ex in ("time_stop", "fixed_2p5r"):
            grid.append(
                {
                    "id": f"R09_w20_{ex}",
                    "family": "R09_ZSCORE_REV",
                    "reopened": False,
                    "cls": FxxR09ZScoreStrategy,
                    "kw": {
                        "window": 20,
                        "z_entry": 2.0,
                        "exit_mode": ex,
                        "max_hold": 16,
                        "stop_atr_mult": s_mult,
                    },
                }
            )
        for ex in ("channel_exit", "fixed_2p5r"):
            grid.append(
                {
                    "id": f"BB_w20_{ex}",
                    "family": "BOLLINGER_REV",
                    "reopened": False,
                    "cls": FxxBollingerStrategy,
                    "kw": {
                        "window": 20,
                        "k": 2.0,
                        "exit_mode": ex,
                        "stop_atr_mult": s_mult,
                    },
                }
            )
        for sess in ("london_open", "ny_open"):
            for ex in ("time_stop", "fixed_2p5r"):
                grid.append(
                    {
                        "id": f"SESS_{sess}_{ex}",
                        "family": "SESSION_BO",
                        "reopened": True,
                        "cls": FxxSessionBreakoutStrategy,
                        "kw": {
                            "session": sess,
                            "exit_mode": ex,
                            "stop_atr_mult": s_mult,
                        },
                    }
                )
        for ex in ("atr_trail", "fixed_2p5r"):
            grid.append(
                {
                    "id": f"SQZ_p60_{ex}",
                    "family": "VOL_SQUEEZE",
                    "reopened": True,
                    "cls": FxxVolSqueezeStrategy,
                    "kw": {
                        "pct_win": 60,
                        "bo_n": 10,
                        "exit_mode": ex,
                        "stop_atr_mult": s_mult,
                    },
                }
            )
        for ex in ("atr_trail", "fixed_2p5r"):
            grid.append(
                {
                    "id": f"MA_10_30_{ex}",
                    "family": "MA_CROSS",
                    "reopened": True,
                    "cls": FxxMACrossStrategy,
                    "kw": {
                        "fast": 10,
                        "slow": 30,
                        "exit_mode": ex,
                        "stop_atr_mult": s_mult,
                    },
                }
            )

    return grid


def slice_with_warmup(
    df: pd.DataFrame, start_str: str, end_str: str | None, warmup_bars: int
) -> pd.DataFrame:
    ts = df["ts"]
    t0 = pd.Timestamp(start_str, tz="UTC")
    idx0 = int(ts.searchsorted(t0, side="left"))
    w0 = max(0, idx0 - warmup_bars)
    if end_str is None:
        return df.iloc[w0:].reset_index(drop=True)
    t1 = pd.Timestamp(end_str, tz="UTC")
    idx1 = int(ts.searchsorted(t1, side="left"))
    return df.iloc[w0:idx1].reset_index(drop=True)


def compute_rolling_dd(eq_ts: list[datetime], eq_vals: np.ndarray, days: int) -> float:
    if len(eq_vals) < 2:
        return 0.0
    s = pd.Series(eq_vals, index=pd.DatetimeIndex(eq_ts)).resample("1D").last().dropna()
    if len(s) < 2:
        return 0.0
    roll_max = s.rolling(window=f"{days}D", min_periods=1).max()
    dd = (roll_max - s) / roll_max.replace(0.0, np.nan)
    val = float(dd.max()) if len(dd) else 0.0
    return val if math.isfinite(val) else 0.0


def metrics_from_window(
    res: BacktestResult,
    t0: datetime,
    t1: datetime | None,
    bars_per_year: float,
) -> tuple[dict[str, Any], list[datetime], np.ndarray, np.ndarray]:
    """Extract causal metrics for [t0, t1) from a BacktestResult."""
    pts = [p for p in res.equity_curve if p.ts >= t0 and (t1 is None or p.ts < t1)]
    trades = [
        tr
        for tr in res.trades
        if tr.entry_ts >= t0 and (t1 is None or tr.entry_ts < t1)
    ]
    skips: dict[str, int] = {}
    for sk in res.skipped:
        if sk.ts >= t0 and (t1 is None or sk.ts < t1):
            k = sk.reason.value
            skips[k] = skips.get(k, 0) + 1

    if len(pts) < 2:
        return (
            {
                "sharpe": 0.0,
                "total_return": 0.0,
                "cagr": 0.0,
                "max_drawdown": 0.0,
                "rolling_5d_dd": 0.0,
                "rolling_20d_dd": 0.0,
                "trade_count": len(trades),
                "win_rate": 0.0,
                "profit_factor": 0.0,
                "total_cost_usd": 0.0,
                "total_swap_usd": 0.0,
                "skewness": 0.0,
                "excess_kurtosis": 0.0,
                "n_bars": 0,
                "skip_counts": skips,
            },
            [],
            np.array([], dtype=float),
            np.array([], dtype=float),
        )

    ts_list = [p.ts for p in pts]
    raw_eq = np.array([p.equity_usd for p in pts], dtype=float)
    r = np.diff(raw_eq) / np.where(raw_eq[:-1] > 0, raw_eq[:-1], 1.0)
    return _metrics_from_returns(ts_list[1:], r, trades, skips, bars_per_year)


def _metrics_from_returns(
    ts_list: list[datetime],
    r: np.ndarray,
    trades: list[Any],
    skips: dict[str, int],
    bars_per_year: float,
) -> tuple[dict[str, Any], list[datetime], np.ndarray, np.ndarray]:
    if len(r) < 2:
        return (
            {
                "sharpe": 0.0,
                "total_return": 0.0,
                "cagr": 0.0,
                "max_drawdown": 0.0,
                "rolling_5d_dd": 0.0,
                "rolling_20d_dd": 0.0,
                "trade_count": len(trades),
                "win_rate": 0.0,
                "profit_factor": 0.0,
                "total_cost_usd": 0.0,
                "total_swap_usd": 0.0,
                "skewness": 0.0,
                "excess_kurtosis": 0.0,
                "n_bars": len(r),
                "skip_counts": skips,
            },
            ts_list,
            np.array([], dtype=float),
            r,
        )

    eq_curve = 500.0 * np.cumprod(1.0 + r)
    peak = np.maximum.accumulate(np.concatenate([[500.0], eq_curve]))[1:]
    max_dd = float(np.max((peak - eq_curve) / np.where(peak > 0, peak, 1.0)))
    total_ret = float(eq_curve[-1] / 500.0 - 1.0)
    years = max(len(r) / bars_per_year, 1e-6)
    cagr = float((max(eq_curve[-1], 1e-6) / 500.0) ** (1.0 / years) - 1.0)

    mu = float(np.mean(r))
    sd = float(np.std(r, ddof=1))
    sharpe = float((mu / sd) * math.sqrt(bars_per_year)) if sd > 1e-12 else 0.0
    if sd > 1e-12:
        z = (r - mu) / sd
        skew = float(np.mean(z**3))
        ekurt = float(np.mean(z**4) - 3.0)
    else:
        skew, ekurt = 0.0, 0.0

    r5_dd = compute_rolling_dd(ts_list, eq_curve, 5)
    r20_dd = compute_rolling_dd(ts_list, eq_curve, 20)

    n_tr = len(trades)
    if n_tr > 0:
        pnls = np.array([t.net_pnl_usd for t in trades], dtype=float)
        win_rate = float(np.mean(pnls > 0))
        gross_w = float(np.sum(pnls[pnls > 0]))
        gross_l = float(-np.sum(pnls[pnls < 0]))
        pf = (
            float(gross_w / gross_l)
            if gross_l > 1e-9
            else (99.0 if gross_w > 0 else 0.0)
        )
        tot_cost = float(
            sum(t.spread_slippage_cost_usd + t.commission_usd for t in trades)
        )
        tot_swap = float(sum(t.swap_usd for t in trades))
    else:
        win_rate, pf, tot_cost, tot_swap = 0.0, 0.0, 0.0, 0.0

    return (
        {
            "sharpe": round(sharpe, 4),
            "total_return": round(total_ret, 4),
            "cagr": round(cagr, 4),
            "max_drawdown": round(max_dd, 4),
            "rolling_5d_dd": round(r5_dd, 4),
            "rolling_20d_dd": round(r20_dd, 4),
            "trade_count": n_tr,
            "win_rate": round(win_rate, 4),
            "profit_factor": round(pf, 4),
            "total_cost_usd": round(tot_cost, 2),
            "total_swap_usd": round(tot_swap, 2),
            "skewness": round(skew, 4),
            "excess_kurtosis": round(ekurt, 4),
            "n_bars": len(r),
            "skip_counts": skips,
        },
        ts_list,
        eq_curve,
        r,
    )


def causal_regime_labels(df: pd.DataFrame) -> pd.Series:
    h = df["high"].to_numpy(dtype=float)
    lo = df["low"].to_numpy(dtype=float)
    c = df["close"].to_numpy(dtype=float)
    n = len(c)
    tr = np.zeros(n)
    tr[1:] = np.maximum(
        h[1:] - lo[1:], np.maximum(np.abs(h[1:] - c[:-1]), np.abs(lo[1:] - c[:-1]))
    )
    up = np.diff(h, prepend=h[0])
    dn = -np.diff(lo, prepend=lo[0])
    plus_dm = np.where((up > dn) & (up > 0), up, 0.0)
    minus_dm = np.where((dn > up) & (dn > 0), dn, 0.0)

    s_tr = pd.Series(tr).ewm(alpha=1.0 / 14.0, adjust=False).mean()
    s_pdm = pd.Series(plus_dm).ewm(alpha=1.0 / 14.0, adjust=False).mean()
    s_mdm = pd.Series(minus_dm).ewm(alpha=1.0 / 14.0, adjust=False).mean()
    pdi = 100.0 * s_pdm / s_tr.replace(0.0, np.nan)
    mdi = 100.0 * s_mdm / s_tr.replace(0.0, np.nan)
    dx = 100.0 * (pdi - mdi).abs() / (pdi + mdi).replace(0.0, np.nan)
    adx = dx.ewm(alpha=1.0 / 14.0, adjust=False).mean().fillna(0.0)

    atr_ratio = s_tr / pd.Series(c).replace(0.0, np.nan)
    med_vol = (
        atr_ratio.rolling(252, min_periods=20)
        .median()
        .fillna(atr_ratio.expanding().median())
    )

    is_trend = adx >= 25.0
    is_hvol = atr_ratio >= med_vol
    labels = np.where(
        is_trend & is_hvol,
        "trend_high_vol",
        np.where(
            is_trend & ~is_hvol,
            "trend_low_vol",
            np.where(~is_trend & is_hvol, "range_high_vol", "range_low_vol"),
        ),
    )
    return pd.Series(labels, index=pd.DatetimeIndex(df["ts"]))


def compute_regime_breakdown(
    eq_ts: list[datetime],
    rets: np.ndarray,
    regime_series: pd.Series,
    bars_per_year: float,
) -> dict[str, Any]:
    if len(rets) < 3:
        return {}
    idx = pd.DatetimeIndex(eq_ts)
    reg = regime_series.reindex(idx, method="ffill").fillna("unknown")
    out: dict[str, Any] = {}
    for q in ("trend_high_vol", "trend_low_vol", "range_high_vol", "range_low_vol"):
        mask = (reg == q).to_numpy()
        cnt = int(mask.sum())
        if cnt < 5:
            out[q] = {
                "bars": cnt,
                "share": round(cnt / max(len(rets), 1), 3),
                "sharpe": 0.0,
                "cum_return": 0.0,
            }
            continue
        rq = rets[mask]
        mu = float(np.mean(rq))
        sd = float(np.std(rq, ddof=1))
        sr = float((mu / sd) * math.sqrt(bars_per_year)) if sd > 1e-12 else 0.0
        cum = float(np.prod(1.0 + rq) - 1.0)
        out[q] = {
            "bars": cnt,
            "share": round(cnt / len(rets), 3),
            "sharpe": round(sr, 3),
            "cum_return": round(cum, 4),
        }
    return out


def make_bt_config(
    tf: str, sym: str, base_rate: float, quote_rate: float, spread_mult: float = 1.0
) -> BacktestConfig:
    return BacktestConfig(
        timeframe=tf,
        bars_per_year=BARS_PER_YEAR[tf],
        risk=RiskConfig(),
        costs=CostConfig(
            spread_stress_mult=spread_mult,
            swaps={
                sym: SwapRateConfig(
                    mode="rate_diff",
                    base_rate_annual=base_rate,
                    quote_rate_annual=quote_rate,
                    broker_markup_annual=0.015,
                )
            },
        ),
    )


def run_one_instrument(sym: str, timeframes: list[str]) -> dict[str, Any]:
    t_start = time.perf_counter()
    conv_sym = CONV_MAP[sym]

    df_carry = pd.read_parquet(resolve_parquet_path("CARRY_3M_DIFF", "D1"))
    sub_c = df_carry[df_carry["symbol"] == sym].sort_values("date")
    c_dates = np.array(
        [pd.Timestamp(d).to_pydatetime().toordinal() for d in sub_c["date"]],
        dtype=np.int64,
    )
    c_diffs = sub_c["diff_base_minus_quote"].to_numpy(dtype=float)

    sub_dev = sub_c[(sub_c["date"] >= "2009-01-01") & (sub_c["date"] <= "2024-12-31")]
    base_rate = float(sub_dev["base_rate"].mean()) / 100.0 if len(sub_dev) else 0.02
    quote_rate = float(sub_dev["quote_rate"].mean()) / 100.0 if len(sub_dev) else 0.02

    profiles = {
        pid: load_profile(ppath, overrides=ResearchOverrides(volume_step_fallback=0.01))
        for pid, ppath in PROFILES.items()
    }

    inst_path = OUT_DIR / "results" / f"{sym}.json"
    trials_path = OUT_DIR / "results" / f"trials_{sym}.jsonl"
    (OUT_DIR / "results").mkdir(parents=True, exist_ok=True)
    if inst_path.exists():
        inst_out: dict[str, Any] = json.loads(inst_path.read_text(encoding="utf-8"))
    else:
        inst_out = {
            "symbol": sym,
            "conversion_pair": conv_sym,
            "swap_calibration_dev": {
                "base_rate_annual": round(base_rate, 5),
                "quote_rate_annual": round(quote_rate, 5),
                "markup_annual": 0.015,
            },
            "profiles": {},
            "trials_count": 0,
        }
    existing_trials: list[dict[str, Any]] = []
    if trials_path.exists():
        for line in trials_path.read_text(encoding="utf-8").splitlines():
            if line.strip():
                existing_trials.append(json.loads(line))

    for tf in timeframes:
        # Skip if already completed on both profiles
        if all(
            tf in inst_out.get("profiles", {}).get(pid, {}).get("timeframes", {})
            for pid in profiles
        ):
            print(f"[SKIP] {sym} {tf} already saved", flush=True)
            continue
        tf_t0 = time.perf_counter()
        trial_records: list[dict[str, Any]] = []
        df_x = load_ohlc_parquet(resolve_parquet_path(sym, tf))
        df_c = load_ohlc_parquet(resolve_parquet_path(conv_sym, tf))
        reg_series = causal_regime_labels(df_x)
        dev_start, oos_global_start, folds, warmup = get_dev_and_folds(tf)
        grid = build_grid(tf, c_dates, c_diffs)
        bpy = BARS_PER_YEAR[tf]

        dev_data = {
            sym: slice_with_warmup(df_x, dev_start, "2025-01-01", warmup),
            conv_sym: slice_with_warmup(df_c, dev_start, "2025-01-01", warmup),
        }
        dev_start_dt = pd.Timestamp(dev_start, tz="UTC").to_pydatetime()
        oos_global_dt = pd.Timestamp(oos_global_start, tz="UTC").to_pydatetime()
        fold_dts = [
            (
                pd.Timestamp(a, tz="UTC").to_pydatetime(),
                pd.Timestamp(b, tz="UTC").to_pydatetime(),
                pd.Timestamp(c, tz="UTC").to_pydatetime(),
                pd.Timestamp(d, tz="UTC").to_pydatetime(),
            )
            for a, b, c, d in folds
        ]

        ho_data = {
            sym: slice_with_warmup(df_x, "2025-01-01", None, warmup),
            conv_sym: slice_with_warmup(df_c, "2025-01-01", None, warmup),
        }
        ho_start_dt = HOLDOUT_START.to_pydatetime()

        for pid, prof in profiles.items():
            inst_out["profiles"].setdefault(pid, {"timeframes": {}, "horizons": {}})
            bt_cfg = make_bt_config(tf, sym, base_rate, quote_rate, spread_mult=1.0)
            eng = BacktestEngine(prof, bt_cfg)

            # 1. Benchmarks on OOS window
            bench_oos: dict[str, Any] = {
                "FLAT": {
                    "sharpe": 0.0,
                    "total_return": 0.0,
                    "max_drawdown": 0.0,
                    "trade_count": 0,
                }
            }
            for bname, bfactory in [
                ("T03_HIST_MEAN", lambda: T03HistoricalMeanStrategy()),
                (
                    "T01_BASE",
                    lambda: T01TSMOMStrategy(
                        lookback_bars=60 if tf == "D1" else 120, rebalance_every_bars=10
                    ),
                ),
                ("BUY_AND_HOLD", lambda: BuyAndHoldStrategy()),
            ]:
                bres = eng.run(
                    dev_data,
                    WarmupGatedStrategy(bfactory(), sym, dev_start_dt),
                    run_id=f"{sym}_{tf}_{pid}_{bname}",
                )
                b_met, _, _, _ = metrics_from_window(
                    bres, oos_global_dt, ho_start_dt, bpy
                )
                bench_oos[bname] = b_met

            # 2. Single strictly-causal pass per config over [dev_start - warmup, 2025-01-01)
            cfg_full_res: dict[str, BacktestResult] = {}
            cfg_oos_results: dict[str, dict[str, Any]] = {}
            cfg_is_fold_sr: dict[str, list[tuple[float, int]]] = {}

            for c in grid:
                cid = c["id"]
                res = eng.run(
                    dev_data,
                    WarmupGatedStrategy(c["cls"](**c["kw"]), sym, dev_start_dt),
                    run_id=f"{sym}_{tf}_{pid}_{cid}",
                )
                cfg_full_res[cid] = res

                # IS fold scores (strictly causal)
                is_scores = []
                for is_dt0, is_dt1, _, _ in fold_dts:
                    im, _, _, _ = metrics_from_window(res, is_dt0, is_dt1, bpy)
                    is_scores.append((im["sharpe"], im["trade_count"]))
                cfg_is_fold_sr[cid] = is_scores

                # Fixed-config OOS metrics over [oos_global_start, 2025-01-01)
                oos_met, _, _, _ = metrics_from_window(
                    res, oos_global_dt, ho_start_dt, bpy
                )
                cfg_oos_results[cid] = {
                    "id": cid,
                    "family": c["family"],
                    "reopened": c["reopened"],
                    "oos_metrics": oos_met,
                }
                sr_ann = oos_met["sharpe"]
                trial_records.append(
                    {
                        "timestamp_utc": datetime.now(UTC).isoformat(
                            timespec="seconds"
                        ),
                        "run_id": f"{sym}_{tf}_{pid}_{cid}_wf_oos",
                        "strategy_name": f"{c['family']}:{cid}",
                        "profile_id": pid,
                        "split": f"wf_oos_{tf}_{sym}",
                        "params": {
                            "symbol": sym,
                            "timeframe": tf,
                            "family": c["family"],
                            "reopened": c["reopened"],
                            "config_id": cid,
                        },
                        "sharpe_annual": sr_ann,
                        "sharpe_per_bar": sr_ann / math.sqrt(bpy) if bpy > 0 else 0.0,
                        "n_obs": oos_met["n_bars"],
                        "skewness": oos_met["skewness"],
                        "excess_kurtosis": oos_met["excess_kurtosis"],
                        "total_return": oos_met["total_return"],
                        "max_drawdown": oos_met["max_drawdown"],
                        "trade_count": oos_met["trade_count"],
                    }
                )

            # 3. Rolling WF IS-selected stitched OOS per family
            families = sorted(set(c["family"] for c in grid))
            family_wf_oos: dict[str, Any] = {}
            for fam in families:
                fam_cfgs = [c for c in grid if c["family"] == fam]
                sel_ids: list[str] = []
                st_ts: list[datetime] = []
                st_r: list[float] = []
                st_trades: list[Any] = []
                st_skips: dict[str, int] = {}
                for fi, (_, _, oos_dt0, oos_dt1) in enumerate(fold_dts):
                    scored = []
                    for c in fam_cfgs:
                        sr, tr = cfg_is_fold_sr[c["id"]][fi]
                        scored.append((1 if tr >= 5 else 0, sr, c["id"]))
                    scored.sort(reverse=True)
                    best_cid = scored[0][2]
                    sel_ids.append(best_cid)
                    fres = cfg_full_res[best_cid]
                    _, fts, _, fr = metrics_from_window(fres, oos_dt0, oos_dt1, bpy)
                    st_ts.extend(fts)
                    st_r.extend(fr.tolist())
                    st_trades.extend(
                        [tr for tr in fres.trades if oos_dt0 <= tr.entry_ts < oos_dt1]
                    )
                    for sk in fres.skipped:
                        if oos_dt0 <= sk.ts < oos_dt1:
                            st_skips[sk.reason.value] = (
                                st_skips.get(sk.reason.value, 0) + 1
                            )
                fam_met, _, _, _ = _metrics_from_returns(
                    st_ts, np.asarray(st_r, dtype=float), st_trades, st_skips, bpy
                )
                family_wf_oos[fam] = {
                    "family": fam,
                    "reopened": fam_cfgs[0]["reopened"],
                    "selected_per_fold": sel_ids,
                    "oos_metrics": fam_met,
                }

            # Pick top fixed config for (sym, tf, pid)
            ranked_cfgs = sorted(
                cfg_oos_results.values(),
                key=lambda x: (
                    1 if x["oos_metrics"]["trade_count"] >= 15 else 0,
                    x["oos_metrics"]["sharpe"],
                ),
                reverse=True,
            )
            best_cfg = ranked_cfgs[0]
            best_cid = best_cfg["id"]
            best_spec = next(c for c in grid if c["id"] == best_cid)

            # Regime breakdown for best fixed config
            _, best_ts, _, best_r = metrics_from_window(
                cfg_full_res[best_cid], oos_global_dt, ho_start_dt, bpy
            )
            best_regime = compute_regime_breakdown(best_ts, best_r, reg_series, bpy)

            # Cost sensitivity (1.0x, 1.5x, 2.0x, 2.5x) for best fixed config on OOS
            cost_sens: dict[str, Any] = {"1.0x": best_cfg["oos_metrics"]}
            if best_cfg["oos_metrics"]["trade_count"] >= 10:
                for mult in (1.5, 2.0, 2.5):
                    eng_m = BacktestEngine(
                        prof,
                        make_bt_config(
                            tf, sym, base_rate, quote_rate, spread_mult=mult
                        ),
                    )
                    m_res = eng_m.run(
                        dev_data,
                        WarmupGatedStrategy(
                            best_spec["cls"](**best_spec["kw"]), sym, dev_start_dt
                        ),
                        run_id=f"{sym}_{tf}_{pid}_{best_cid}_c{mult}",
                    )
                    m_met, _, _, _ = metrics_from_window(
                        m_res, oos_global_dt, ho_start_dt, bpy
                    )
                    cost_sens[f"{mult:.1f}x"] = m_met

            # Parameter sensitivity (all configs in best family)
            param_sens = [
                {
                    "id": x["id"],
                    "sharpe": x["oos_metrics"]["sharpe"],
                    "total_return": x["oos_metrics"]["total_return"],
                    "trade_count": x["oos_metrics"]["trade_count"],
                }
                for x in cfg_oos_results.values()
                if x["family"] == best_cfg["family"]
            ]

            # One-shot locked holdout (fresh $500 equity, causal pre-2025 warmup) ONLY if OOS SR > 0 and trades >= 15
            if (
                best_cfg["oos_metrics"]["sharpe"] > 0.0
                and best_cfg["oos_metrics"]["trade_count"] >= 15
            ):
                ho_stress: dict[str, Any] = {}
                for mult in COST_STRESS_MULTS:
                    eng_h = BacktestEngine(
                        prof,
                        make_bt_config(
                            tf, sym, base_rate, quote_rate, spread_mult=mult
                        ),
                    )
                    h_res = eng_h.run(
                        ho_data,
                        WarmupGatedStrategy(
                            best_spec["cls"](**best_spec["kw"]), sym, ho_start_dt
                        ),
                        run_id=f"{sym}_{tf}_{pid}_{best_cid}_ho_{mult}",
                    )
                    h_met, _, _, _ = metrics_from_window(h_res, ho_start_dt, None, bpy)
                    ho_stress[f"{mult:.1f}x"] = h_met
                ho_bench: dict[str, Any] = {
                    "FLAT": {"sharpe": 0.0, "total_return": 0.0}
                }
                eng_h1 = BacktestEngine(
                    prof,
                    make_bt_config(tf, sym, base_rate, quote_rate, spread_mult=1.0),
                )
                for bname, bfactory in [
                    ("T03_HIST_MEAN", lambda: T03HistoricalMeanStrategy()),
                    ("BUY_AND_HOLD", lambda: BuyAndHoldStrategy()),
                ]:
                    bh_res = eng_h1.run(
                        ho_data,
                        WarmupGatedStrategy(bfactory(), sym, ho_start_dt),
                        run_id=f"{sym}_{tf}_{pid}_{bname}_ho",
                    )
                    bh_met, _, _, _ = metrics_from_window(
                        bh_res, ho_start_dt, None, bpy
                    )
                    ho_bench[bname] = bh_met
                ho_obj: dict[str, Any] = {
                    "evaluated": True,
                    "config_id": best_cid,
                    "family": best_cfg["family"],
                    "reopened": best_cfg["reopened"],
                    "contamination_label": "clean"
                    if best_cfg["reopened"]
                    else "partially_contaminated",
                    "metrics_by_cost": ho_stress,
                    "benchmarks_holdout": ho_bench,
                }
            else:
                ho_obj = {
                    "evaluated": False,
                    "reason": f"Not nominated (OOS SR={best_cfg['oos_metrics']['sharpe']:.3f}, trades={best_cfg['oos_metrics']['trade_count']})",
                }

            inst_out["profiles"][pid]["timeframes"][tf] = {
                "benchmarks_oos": bench_oos,
                "best_fixed_config": best_cfg,
                "best_regime_breakdown": best_regime,
                "cost_sensitivity_oos": cost_sens,
                "param_sensitivity_oos": param_sens,
                "family_wf_oos": family_wf_oos,
                "holdout": ho_obj,
                "all_configs_oos": {
                    k: v["oos_metrics"] for k, v in cfg_oos_results.items()
                },
            }

        # Incremental save after every timeframe
        existing_trials = [
            r for r in existing_trials if r.get("params", {}).get("timeframe") != tf
        ]
        existing_trials.extend(trial_records)
        inst_out["trials_count"] = len(existing_trials)
        inst_out["elapsed_sec"] = round(time.perf_counter() - t_start, 2)
        inst_path.write_text(json.dumps(inst_out, indent=2), encoding="utf-8")
        with trials_path.open("w", encoding="utf-8") as fh:
            for rec in existing_trials:
                fh.write(json.dumps(rec) + "\n")
        print(
            f"[SAVE] {sym} {tf} in {time.perf_counter() - tf_t0:.1f}s | tf_trials={len(trial_records)} | sym_total={len(existing_trials)}",
            flush=True,
        )

    return inst_out


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--symbols", nargs="+", default=CROSSES)
    parser.add_argument("--timeframes", nargs="+", default=["D1", "H4", "H1", "M15"])
    parser.add_argument("--workers", type=int, default=4)
    args = parser.parse_args()

    t0 = time.perf_counter()
    print(
        f"Starting Gate 3B FX Crosses discovery: {len(args.symbols)} symbols x {args.timeframes} on {args.workers} workers",
        flush=True,
    )

    results: list[dict[str, Any]] = []
    if args.workers <= 1 or len(args.symbols) == 1:
        for sym in args.symbols:
            results.append(run_one_instrument(sym, args.timeframes))
    else:
        with concurrent.futures.ProcessPoolExecutor(max_workers=args.workers) as ex:
            futs = {
                ex.submit(run_one_instrument, sym, args.timeframes): sym
                for sym in args.symbols
            }
            for fut in concurrent.futures.as_completed(futs):
                results.append(fut.result())

    all_trials: list[dict[str, Any]] = []
    for sym in args.symbols:
        p = OUT_DIR / "results" / f"trials_{sym}.jsonl"
        if p.exists():
            for line in p.read_text(encoding="utf-8").splitlines():
                if line.strip():
                    all_trials.append(json.loads(line))
    with (OUT_DIR / "trials_ledger.jsonl").open("w", encoding="utf-8") as fh:
        for rec in all_trials:
            fh.write(json.dumps(rec) + "\n")

    n_total = len(all_trials)
    sr_bars = [
        float(r["sharpe_per_bar"])
        for r in all_trials
        if math.isfinite(float(r["sharpe_per_bar"]))
    ]
    sr_var = float(np.var(sr_bars, ddof=1)) if len(sr_bars) > 1 else 0.001

    summary_rows = []
    for r in sorted(
        results,
        key=lambda x: CROSSES.index(x["symbol"]) if x["symbol"] in CROSSES else 99,
    ):
        sym = r["symbol"]
        for pid, pdata in r["profiles"].items():
            for horizon, tfs in [("swing", ["D1", "H4"]), ("intraday", ["H1", "M15"])]:
                avail = [tf for tf in tfs if tf in pdata["timeframes"]]
                if not avail:
                    continue
                best_tf = max(
                    avail,
                    key=lambda tf: (
                        1
                        if pdata["timeframes"][tf]["best_fixed_config"]["oos_metrics"][
                            "trade_count"
                        ]
                        >= 15
                        else 0,
                        pdata["timeframes"][tf]["best_fixed_config"]["oos_metrics"][
                            "sharpe"
                        ],
                    ),
                )
                tf_data = pdata["timeframes"][best_tf]
                bfc = tf_data["best_fixed_config"]
                m = bfc["oos_metrics"]
                bpy = BARS_PER_YEAR[best_tf]
                sr_bar = m["sharpe"] / math.sqrt(bpy) if bpy > 0 else 0.0
                dsr_res = deflated_sharpe_ratio(
                    observed_sr=sr_bar,
                    n_trials=max(n_total, 1),
                    n_obs=max(m["n_bars"], 3),
                    skew=m["skewness"],
                    excess_kurtosis=m["excess_kurtosis"],
                    sr_var=max(sr_var, 1e-8),
                    annualized=False,
                )
                dsr_val = float(dsr_res.dsr)

                cs20 = (
                    tf_data["cost_sensitivity_oos"].get("2.0x", {}).get("sharpe", -99.0)
                )
                cs25 = (
                    tf_data["cost_sensitivity_oos"].get("2.5x", {}).get("sharpe", -99.0)
                )
                ho = tf_data.get("holdout", {})
                ho_sr = (
                    ho.get("metrics_by_cost", {}).get("1.0x", {}).get("sharpe")
                    if ho.get("evaluated")
                    else None
                )
                ho_sr20 = (
                    ho.get("metrics_by_cost", {}).get("2.0x", {}).get("sharpe")
                    if ho.get("evaluated")
                    else None
                )
                ho_sr25 = (
                    ho.get("metrics_by_cost", {}).get("2.5x", {}).get("sharpe")
                    if ho.get("evaluated")
                    else None
                )

                t03_sr = (
                    tf_data["benchmarks_oos"]
                    .get("T03_HIST_MEAN", {})
                    .get("sharpe", 0.0)
                )
                bh_sr = (
                    tf_data["benchmarks_oos"].get("BUY_AND_HOLD", {}).get("sharpe", 0.0)
                )

                if (
                    m["sharpe"] >= 0.35
                    and m["trade_count"] >= 30
                    and m["sharpe"] > max(0.0, t03_sr, bh_sr)
                    and cs20 > 0.0
                    and (dsr_val >= 0.50 or (ho_sr is not None and ho_sr > 0.0))
                ):
                    verdict = "ADMIT-CANDIDATE"
                elif (
                    m["sharpe"] >= 0.15 and m["trade_count"] >= 20 and m["sharpe"] > 0.0
                ):
                    verdict = "WATCHLIST"
                else:
                    verdict = "NO TRADE"

                h_obj = {
                    "best_timeframe": best_tf,
                    "best_config": bfc["id"],
                    "family": bfc["family"],
                    "reopened": bfc["reopened"],
                    "oos_sharpe": m["sharpe"],
                    "oos_return": m["total_return"],
                    "oos_max_dd": m["max_drawdown"],
                    "oos_r5d_dd": m["rolling_5d_dd"],
                    "oos_r20d_dd": m["rolling_20d_dd"],
                    "oos_trades": m["trade_count"],
                    "oos_sr_1p5x": tf_data["cost_sensitivity_oos"]
                    .get("1.5x", {})
                    .get("sharpe"),
                    "oos_sr_2p0x": cs20 if cs20 > -90 else None,
                    "oos_sr_2p5x": cs25 if cs25 > -90 else None,
                    "dsr_full_N": round(dsr_val, 4),
                    "holdout_evaluated": bool(ho.get("evaluated")),
                    "holdout_contamination": ho.get("contamination_label"),
                    "holdout_sharpe_1p0x": ho_sr,
                    "holdout_sharpe_2p0x": ho_sr20,
                    "holdout_sharpe_2p5x": ho_sr25,
                    "verdict": verdict,
                }
                pdata["horizons"][horizon] = h_obj
                summary_rows.append(
                    {"symbol": sym, "profile": pid, "horizon": horizon, **h_obj}
                )

        (OUT_DIR / "results" / f"{sym}.json").write_text(
            json.dumps(r, indent=2), encoding="utf-8"
        )

    summary = {
        "total_trials": n_total,
        "sharpe_per_bar_variance": round(sr_var, 8),
        "elapsed_total_sec": round(time.perf_counter() - t0, 2),
        "rows": summary_rows,
    }
    (OUT_DIR / "results" / "summary.json").write_text(
        json.dumps(summary, indent=2), encoding="utf-8"
    )
    print(
        f"=== ALL DONE in {summary['elapsed_total_sec']}s | Total trials N={n_total} ===",
        flush=True,
    )


if __name__ == "__main__":
    main()
