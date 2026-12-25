"""Post-processing: benchmarks, fixed-config OOS evaluation, sensitivities, regimes, DSR, holdout."""

from __future__ import annotations

import json
import sys
from collections import Counter
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import run_dev as R  # noqa: E402
from apexbt import (
    BacktestEngine,
    BuyAndHoldStrategy,
    T03HistoricalMeanStrategy,  # noqa: E402
    deflated_sharpe_ratio,
    load_universe,
)
from apexbt.validation import _run_window_with_warmup  # noqa: E402

OUT = HERE / "results"


def folds_for(tf: str, df: pd.DataFrame):
    is_b, oos_b, warm = R.WF[tf]
    dev = df[df.ts < R.HOLDOUT].reset_index(drop=True)
    out = []
    start = 0
    while start + is_b + oos_b <= len(dev):
        o0 = dev.ts.iloc[start + is_b]
        o1 = dev.ts.iloc[start + is_b + oos_b - 1]
        out.append((o0, o1))
        start += oos_b
    return out


def run_fixed_wf(tf, prof, strat_factory, swap=0.15, stress=1.0, data=None):
    df = data if data is not None else load_universe(["BTCUSD"], tf)["BTCUSD"]
    eng = BacktestEngine(R.profile(prof), R.bt_cfg(tf, swap, stress))
    warm = R.WF[tf][2]
    curves, trades, skips = [], [], Counter()
    for o0, o1 in folds_for(tf, df):
        res = _run_window_with_warmup(
            eng, {"BTCUSD": df}, strat_factory(), o0, o1, warm, run_id="fixed_oos"
        )
        curves.append(R.daily_equity(res.equity_curve))
        trades += res.trades
        skips.update(s.reason.value for s in res.skipped)
    return R.stitch(curves), trades, dict(skips)


def run_holdout(tf, prof, strat_factory, swap=0.15, stress=1.0, data=None):
    df = data if data is not None else load_universe(["BTCUSD"], tf)["BTCUSD"]
    eng = BacktestEngine(R.profile(prof), R.bt_cfg(tf, swap, stress))
    warm = R.WF[tf][2]
    end = df.ts.iloc[-1]
    res = _run_window_with_warmup(
        eng, {"BTCUSD": df}, strat_factory(), R.HOLDOUT, end, warm, run_id="holdout"
    )
    return (
        R.daily_equity(res.equity_curve),
        res.trades,
        dict(Counter(s.reason.value for s in res.skipped)),
    )


def regime_labels(tf: str) -> pd.DataFrame:
    """Causal daily regime labels from D1 closes: trend/range x high/low vol, shifted by one day."""
    d = load_universe(["BTCUSD"], "D1")["BTCUSD"].copy()
    c = d.close
    tr = np.maximum(
        d.high - d.low,
        np.maximum((d.high - c.shift()).abs(), (d.low - c.shift()).abs()),
    )
    atr = tr.rolling(14).mean()
    strength = (c - c.shift(60)).abs() / (atr * np.sqrt(60))
    vol = atr / c
    volmed = vol.rolling(365, min_periods=90).median()
    lab = pd.DataFrame(
        {
            "trend": np.where(strength > 1.0, "trend", "range"),
            "vol": np.where(vol > volmed, "highvol", "lowvol"),
        },
        index=pd.DatetimeIndex(d.ts).normalize(),
    )
    return lab.shift(1)  # label known at the start of the day


def regime_breakdown(eq: pd.Series, lab: pd.DataFrame) -> dict[str, Any]:
    d = eq.resample("1D").last().dropna()
    r = d.pct_change().dropna()
    r.index = r.index.normalize()
    j = lab.reindex(r.index)
    out = {}
    for t in ("trend", "range"):
        for v in ("highvol", "lowvol"):
            m = (j.trend == t) & (j.vol == v)
            rr = r[m.values]
            sr = (
                float(rr.mean() / rr.std(ddof=1) * np.sqrt(365))
                if len(rr) > 5 and rr.std(ddof=1) > 0
                else 0.0
            )
            out[f"{t}_{v}"] = {
                "days": int(m.sum()),
                "sharpe": sr,
                "sum_ret_pct": float(rr.sum() * 100),
            }
    return out


def dsr_daily(
    eq: pd.Series, n_trials: int, sr_var_daily: float | None
) -> dict[str, float]:
    d = eq.resample("1D").last().dropna()
    r = d.pct_change().dropna()
    if len(r) < 10 or r.std(ddof=1) == 0:
        return {"dsr": 0.0, "sr_daily": 0.0}
    sr = float(r.mean() / r.std(ddof=1))
    res = deflated_sharpe_ratio(
        observed_sr=sr,
        n_trials=n_trials,
        n_obs=len(r),
        skew=float(r.skew()),
        excess_kurtosis=float(r.kurt()),
        sr_var=sr_var_daily,
        annualized=False,
    )
    return {
        "dsr": float(res.dsr),
        "sr_daily": sr,
        "sr_annual": sr * np.sqrt(365),
        "n_obs": len(r),
        "n_trials": n_trials,
        "expected_max_sr_annual": float(res.expected_max_sr) * np.sqrt(365),
    }
