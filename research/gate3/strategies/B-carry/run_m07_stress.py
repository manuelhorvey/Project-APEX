"""Gate 3 Specialist B — M07 Momentum/Carry Crash Stress Test (Diagnostic).

Stresses M03(a) carry-tilted trend, M03(b) concentrated carry book, and T01 TSMOM benchmark
through four historical crash episodes on Exness Standard Cent (D1):
  1. 2008 GFC FX Carry Crash (2008-07-01 .. 2009-03-31)
  2. 2015 SNB CHF Unpeg (2015-01-01 .. 2015-02-28)
  3. 2020 March COVID Liquidity Shock (2020-02-15 .. 2020-04-30)
  4. 2022 Rate-Shock / BOJ Intervention / GBP Mini-Budget (2022-01-01 .. 2022-12-31)

Compares owner 2.5% daily DD halt (ON) vs diagnostic unhalted run (daily_dd_halt_pct=1.0).
"""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
from scipy import stats

sys.path.insert(0, str(Path(__file__).resolve().parent))

from apexbt import (
    BacktestConfig,
    ResearchOverrides,
    RiskConfig,
    T01TSMOMStrategy,
    load_profile,
    load_universe,
)
from apexbt.metrics import equity_returns
from carry_engine import (
    PROFILES_DIR,
    CarryRateLookup,
    TimeVaryingSwapBacktestEngine,
)
from strategies import M03aCarryTiltT01, M03bConcentratedCarry

OUT_DIR = Path(__file__).resolve().parent
FX15 = [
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
]
EPISODES = [
    ("2008_GFC", "2008-07-01", "2009-03-31"),
    ("2015_CHF_UNPEG", "2015-01-01", "2015-02-28"),
    ("2020_COVID", "2020-02-15", "2020-04-30"),
    ("2022_RATE_SHOCK", "2022-01-01", "2022-12-31"),
]


def episode_stats(ec: list[Any], start_str: str, end_str: str) -> dict[str, Any]:
    t0 = pd.Timestamp(start_str, tz="UTC")
    t1 = pd.Timestamp(end_str, tz="UTC") + pd.Timedelta(days=1)
    pts = [p for p in ec if t0 <= pd.Timestamp(p.ts) < t1]
    if len(pts) < 2:
        return {"n_bars": len(pts)}
    eq = np.array([p.equity_usd for p in pts], dtype=np.float64)
    rets = np.diff(eq) / np.where(eq[:-1] > 0, eq[:-1], 1.0)
    peak = np.maximum.accumulate(eq)
    dd = (peak - eq) / np.where(peak > 0, peak, 1.0)
    halt_days = sum(1 for p in pts if p.halted)
    max_daily_dd_seen = max(float(p.daily_dd_pct) for p in pts)
    return {
        "n_bars": len(pts),
        "return_pct": round((eq[-1] / eq[0] - 1.0) * 100.0, 2),
        "max_dd_pct": round(float(np.max(dd)) * 100.0, 2),
        "worst_day_pct": round(float(np.min(rets)) * 100.0, 2),
        "best_day_pct": round(float(np.max(rets)) * 100.0, 2),
        "skewness": round(float(stats.skew(rets)) if np.std(rets) > 1e-12 else 0.0, 3),
        "excess_kurtosis": round(
            float(stats.kurtosis(rets)) if np.std(rets) > 1e-12 else 0.0, 3
        ),
        "halt_bars": halt_days,
        "max_daily_dd_pct_seen": round(max_daily_dd_seen * 100.0, 2),
    }


def main() -> None:
    carry = CarryRateLookup()
    cent = load_profile(
        str(PROFILES_DIR / "exness-standard-cent.json"),
        overrides=ResearchOverrides(volume_step_fallback=0.01),
    )
    raw_d1 = load_universe(FX15, "D1")
    dev_d1 = {
        s: df[
            (df["ts"] >= pd.Timestamp("2007-10-01", tz="UTC"))
            & (df["ts"] < pd.Timestamp("2025-01-01", tz="UTC"))
        ].reset_index(drop=True)
        for s, df in raw_d1.items()
    }

    configs = {
        "M03a_modal": lambda: M03aCarryTiltT01(
            carry,
            lookback_bars=60,
            rebalance_every_bars=21,
            stop_atr_mult=2.0,
            min_carry_pct=-0.5,
        ),
        "M03a_strict_pos": lambda: M03aCarryTiltT01(
            carry,
            lookback_bars=60,
            rebalance_every_bars=21,
            stop_atr_mult=1.5,
            min_carry_pct=0.0,
        ),
        "M03b_modal": lambda: M03bConcentratedCarry(
            carry,
            top_k=2,
            min_carry_pct=1.0,
            rebalance_every_bars=63,
            stop_atr_mult=2.5,
        ),
        "M03b_monthly_k2": lambda: M03bConcentratedCarry(
            carry,
            top_k=2,
            min_carry_pct=1.5,
            rebalance_every_bars=21,
            stop_atr_mult=1.5,
        ),
        "T01_bench": lambda: T01TSMOMStrategy(
            lookback_bars=60, rebalance_every_bars=21, stop_atr_mult=1.5
        ),
    }

    out: dict[str, Any] = {}
    for name, sfn in configs.items():
        out[name] = {}
        for mode, halt_pct in [("halt_2.5pct", 0.025), ("no_halt_diag", 1.0)]:
            cfg = BacktestConfig(
                timeframe="D1",
                bars_per_year=252.0,
                risk=RiskConfig(daily_dd_halt_pct=halt_pct),
            )
            eng = TimeVaryingSwapBacktestEngine(
                profile=cent, config=cfg, carry_lookup=carry, broker_markup_annual=0.015
            )
            res = eng.run(dev_d1, sfn(), run_id=f"m07_{name}_{mode}")
            full_rets = equity_returns(res.equity_curve)
            ep_map = {
                "full_dev": {
                    "sharpe": round(res.metrics["sharpe"], 3),
                    "cagr_pct": round(res.metrics["cagr"] * 100.0, 2),
                    "max_dd_pct": round(res.metrics["max_drawdown"] * 100.0, 2),
                    "skewness": round(float(res.metrics["skewness"]), 3),
                    "excess_kurtosis": round(float(res.metrics["excess_kurtosis"]), 3),
                    "halt_bars": int(res.metrics["halt_bars"]),
                    "worst_day_pct": round(float(np.min(full_rets)) * 100.0, 2)
                    if len(full_rets)
                    else 0.0,
                }
            }
            for ep_name, s_dt, e_dt in EPISODES:
                ep_map[ep_name] = episode_stats(res.equity_curve, s_dt, e_dt)
            out[name][mode] = ep_map

        h = out[name]["halt_2.5pct"]
        nh = out[name]["no_halt_diag"]
        print(f"\n=== {name} ===")
        print(
            f"  FULL DEV: Halt2.5% DD={h['full_dev']['max_dd_pct']}% Skew={h['full_dev']['skewness']} Halts={h['full_dev']['halt_bars']} | NoHalt DD={nh['full_dev']['max_dd_pct']}%"
        )
        for ep_name, _, _ in EPISODES:
            eh, enh = h[ep_name], nh[ep_name]
            print(
                f"  {ep_name:15s}: Ret={eh['return_pct']:+6.2f}% MaxDD={eh['max_dd_pct']:5.2f}% WorstDay={eh['worst_day_pct']:+6.2f}% "
                f"Skew={eh['skewness']:+5.2f} Halts={eh['halt_bars']} | NoHalt Ret={enh['return_pct']:+6.2f}% MaxDD={enh['max_dd_pct']:5.2f}%"
            )

    (OUT_DIR / "results_m07_stress.json").write_text(json.dumps(out, indent=2))
    print("\nSaved results_m07_stress.json")


if __name__ == "__main__":
    main()
