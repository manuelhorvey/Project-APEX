"""Stage 1: Generate exact component strategy histories via apexbt.BacktestEngine.

Imports audited and fixed strategy implementations directly from Gate 3B folders.
Runs each candidate on its native timeframe (D1 / H4 / M15) under exact Exness broker profiles
(exness-standard-cent primary; exness-standard secondary for FX) and caches:
  - results/components_cent.json
  - results/components_standard.json
  - results/market_regimes.json (strictly causal daily regime labels + B&H returns)

Max 2 workers. Research only; no repo changes, no broker connections.
"""

from __future__ import annotations

import importlib.util
import json
import math
import os
import sys
import time
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

# Paths: override profiles with APEX_PROFILES_DIR; defaults are relative to the repository.
# Gate 3B strategy code lives in research/gate3b; market data comes from apexbt
# ($APEX_DATA_ROOT, otherwise research/gate3/data).
_REPO_ROOT = Path(__file__).resolve().parents[3]
G3B = _REPO_ROOT / "research" / "gate3b"
OUT_DIR = Path(__file__).resolve().parent
RES_DIR = OUT_DIR / "results"
PROFILES_DIR = Path(
    os.environ.get(
        "APEX_PROFILES_DIR", _REPO_ROOT / "research" / "brokers" / "profiles"
    )
)

BARS_PER_YEAR: dict[str, float] = {
    "D1": 252.0,
    "H4": 252.0 * 6.0,
    "H1": 252.0 * 24.0,
    "M15": 252.0 * 96.0,
}

# Pre-declared candidate pool (matches PLAN.md exactly)
CANDIDATES_CENT: list[dict[str, Any]] = [
    # BTCUSD (4)
    {
        "id": "BTC_T09_H4",
        "instrument": "BTCUSD",
        "tf": "H4",
        "group": "btc",
        "fam": "T09",
        "params": {
            "channels": (20, 40, 80, 160),
            "stop_atr_mult": 2.0,
            "mode": "long_short",
        },
    },
    {
        "id": "BTC_T09_D1",
        "instrument": "BTCUSD",
        "tf": "D1",
        "group": "btc",
        "fam": "T09",
        "params": {
            "channels": (10, 20, 40, 80),
            "stop_atr_mult": 2.0,
            "mode": "long_short",
        },
    },
    {
        "id": "BTC_ROC_EXITS_H4",
        "instrument": "BTCUSD",
        "tf": "H4",
        "group": "btc",
        "fam": "ROC_EXITS",
        "params": {
            "roc_d": 20,
            "exit_mode": "trail",
            "trail_k": 2.5,
            "stop_atr_mult": 2.0,
            "mode": "long_short",
        },
    },
    {
        "id": "BTC_VOLEXP_EXITS_H4",
        "instrument": "BTCUSD",
        "tf": "H4",
        "group": "btc",
        "fam": "VOLEXP_EXITS",
        "params": {
            "k": 1.0,
            "exit_mode": "time",
            "time_bars": 120,
            "stop_atr_mult": 2.0,
            "mode": "long_short",
        },
    },
    # XAUUSD (3)
    {
        "id": "XAU_T09_H4",
        "instrument": "XAUUSD",
        "tf": "H4",
        "group": "metals",
        "cls": "T09MetalsDonchian",
        "params": {
            "target_symbol": "XAUUSD",
            "channels": ((20, 10),),
            "exit_mode": "atr_trail",
            "stop_atr_mult": 2.0,
        },
    },
    {
        "id": "XAU_T01_H4",
        "instrument": "XAUUSD",
        "tf": "H4",
        "group": "metals",
        "cls": "T01MetalsTSMOM",
        "params": {
            "target_symbol": "XAUUSD",
            "lookback": 30,
            "exit_mode": "atr_trail",
            "stop_atr_mult": 2.0,
        },
    },
    {
        "id": "XAU_T01_GSR_FIX_H4",
        "instrument": "XAUUSD",
        "tf": "H4",
        "group": "metals_gsr",
        "cls": "GSRFilteredStrategy",
        "params": {
            "target_symbol": "XAUUSD",
            "lookback": 30,
            "exit_mode": "atr_trail",
            "stop_atr_mult": 2.0,
            "filter_mode": "metal_agree",
        },
    },
    # NZDJPY (2)
    {
        "id": "NZDJPY_SQZ_H4",
        "instrument": "NZDJPY",
        "tf": "H4",
        "group": "fxx",
        "cls": "FxxVolSqueezeStrategy",
        "params": {
            "pct_win": 60,
            "bo_n": 10,
            "exit_mode": "fixed_2p5r",
            "stop_atr_mult": 1.5,
        },
    },
    {
        "id": "NZDJPY_T09_D1",
        "instrument": "NZDJPY",
        "tf": "D1",
        "group": "fxx",
        "cls": "FxxT09DonchianStrategy",
        "params": {"entry_n": 20, "exit_mode": "fixed_2p5r", "stop_atr_mult": 1.5},
    },
    # USDJPY (3)
    {
        "id": "USDJPY_ORBLON_M15",
        "instrument": "USDJPY",
        "tf": "M15",
        "group": "fxm",
        "cls": "FX_SessionORB",
        "params": {
            "session_name": "ORB_LONDON",
            "range_start_h": 7,
            "range_end_h": 8,
            "entry_end_h": 12,
            "flat_h": 17,
            "exit_mode": "time_stop",
            "stop_atr_mult": 1.0,
        },
    },
    {
        "id": "USDJPY_ORBASIA_M15",
        "instrument": "USDJPY",
        "tf": "M15",
        "group": "fxm",
        "cls": "FX_SessionORB",
        "params": {
            "session_name": "ORB_ASIAN",
            "range_start_h": 0,
            "range_end_h": 6,
            "entry_end_h": 11,
            "flat_h": 17,
            "exit_mode": "time_stop",
            "stop_atr_mult": 1.0,
        },
    },
    {
        "id": "USDJPY_R09_D1",
        "instrument": "USDJPY",
        "tf": "D1",
        "group": "fxm",
        "cls": "FX_R09_ZScore",
        "params": {
            "window": 20,
            "z_entry": 2.5,
            "exit_mode": "time_stop",
            "stop_atr_mult": 1.0,
            "max_hold_bars": 10,
        },
    },
    # GBPJPY (2)
    {
        "id": "GBPJPY_CARRY_H4",
        "instrument": "GBPJPY",
        "tf": "H4",
        "group": "fxx_carry",
        "cls": "FxxCarryTiltStrategy",
        "params": {"entry_n": 20, "exit_mode": "channel_exit", "stop_atr_mult": 1.5},
    },
    {
        "id": "GBPJPY_T01_H4",
        "instrument": "GBPJPY",
        "tf": "H4",
        "group": "fxx",
        "cls": "FxxT01Strategy",
        "params": {
            "lookback": 60,
            "rebalance": 10,
            "exit_mode": "atr_trail",
            "stop_atr_mult": 1.5,
        },
    },
    # EURJPY (2)
    {
        "id": "EURJPY_T01_D1",
        "instrument": "EURJPY",
        "tf": "D1",
        "group": "fxx",
        "cls": "FxxT01Strategy",
        "params": {
            "lookback": 120,
            "rebalance": 10,
            "exit_mode": "fixed_2p5r",
            "stop_atr_mult": 1.5,
        },
    },
    {
        "id": "EURJPY_T09_D1",
        "instrument": "EURJPY",
        "tf": "D1",
        "group": "fxx",
        "cls": "FxxT09DonchianStrategy",
        "params": {"entry_n": 20, "exit_mode": "channel_exit", "stop_atr_mult": 1.5},
    },
    # GBPUSD (2)
    {
        "id": "GBPUSD_R09_D1",
        "instrument": "GBPUSD",
        "tf": "D1",
        "group": "fxm",
        "cls": "FX_R09_ZScore",
        "params": {
            "window": 20,
            "z_entry": 2.5,
            "exit_mode": "fixed_2.5R",
            "stop_atr_mult": 1.0,
            "max_hold_bars": 10,
        },
    },
    {
        "id": "GBPUSD_T09_D1",
        "instrument": "GBPUSD",
        "tf": "D1",
        "group": "fxm",
        "cls": "FX_T09_Donchian",
        "params": {"entry_n": 20, "exit_mode": "channel_exit", "stop_atr_mult": 1.5},
    },
    # BRENT (2)
    {
        "id": "BRENT_SEAS_D1",
        "instrument": "BRENT",
        "tf": "D1",
        "group": "energy",
        "cls": "EnergySeasonalityStrategy",
        "params": {
            "mode": "driving_seasonal",
            "exit_mode": "signal",
            "stop_atr_mult": 1.5,
        },
    },
    {
        "id": "BRENT_T09_D1",
        "instrument": "BRENT",
        "tf": "D1",
        "group": "energy",
        "cls": "T09DonchianStrategy",
        "params": {
            "channels": (20, 40, 60, 80),
            "exit_mode": "channel_exit",
            "stop_atr_mult": 1.5,
        },
    },
    # WTI (2)
    {
        "id": "WTI_T09_D1",
        "instrument": "WTI",
        "tf": "D1",
        "group": "energy",
        "cls": "T09DonchianStrategy",
        "params": {
            "channels": (20, 40, 60, 80),
            "exit_mode": "channel_exit",
            "stop_atr_mult": 1.5,
        },
    },
    {
        "id": "WTI_SEAS_D1",
        "instrument": "WTI",
        "tf": "D1",
        "group": "energy",
        "cls": "EnergySeasonalityStrategy",
        "params": {
            "mode": "driving_seasonal",
            "exit_mode": "signal",
            "stop_atr_mult": 1.5,
        },
    },
]

FX_INSTRUMENTS = {"NZDJPY", "USDJPY", "GBPJPY", "EURJPY", "GBPUSD"}
CANDIDATES_STANDARD = [c for c in CANDIDATES_CENT if c["instrument"] in FX_INSTRUMENTS]


def _load_mod(name: str, path: Path):
    if name in sys.modules:
        return sys.modules[name]
    p_dir = str(path.parent)
    if p_dir not in sys.path:
        sys.path.insert(0, p_dir)
    spec = importlib.util.spec_from_file_location(name, path)
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


def _slice_with_warmup(df: pd.DataFrame, start_str: str, warmup: int) -> pd.DataFrame:
    ts = pd.to_datetime(df["ts"], utc=True)
    t0 = pd.Timestamp(start_str, tz="UTC")
    idx0 = int(ts.searchsorted(t0, side="left"))
    w0 = max(0, idx0 - warmup)
    return df.iloc[w0:].reset_index(drop=True)


def _compute_daily_metrics(
    dates: list[str], rets: list[float], start: str, end: str
) -> dict[str, float]:
    arr = np.array([r for d, r in zip(dates, rets) if start <= d <= end], dtype=float)
    if len(arr) < 2:
        return {
            "n_days": int(len(arr)),
            "total_return": 0.0,
            "cagr": 0.0,
            "sharpe": 0.0,
            "max_dd": 0.0,
        }
    eq = np.cumprod(1.0 + arr)
    tot = float(eq[-1] - 1.0)
    yrs = len(arr) / 252.0
    cagr = float(eq[-1] ** (1.0 / max(yrs, 1e-6)) - 1.0) if eq[-1] > 0 else -1.0
    sd = float(np.std(arr, ddof=1))
    sr = float(np.mean(arr) / sd * math.sqrt(252.0)) if sd > 1e-12 else 0.0
    peak = np.maximum.accumulate(eq)
    mdd = float(np.max((peak - eq) / np.where(peak > 0, peak, 1.0)))
    return {
        "n_days": int(len(arr)),
        "total_return": round(tot, 6),
        "cagr": round(cagr, 6),
        "sharpe": round(sr, 4),
        "max_dd": round(mdd, 6),
    }


def run_candidate(task: tuple[dict[str, Any], str]) -> dict[str, Any]:
    spec, profile_id = task
    t0 = time.perf_counter()

    from apexbt.broker import load_profile
    from apexbt.config import (
        BacktestConfig,
        CostConfig,
        ResearchOverrides,
        RiskConfig,
        SwapRateConfig,
    )
    from apexbt.data import load_ohlc_parquet, resolve_parquet_path
    from apexbt.engine import BacktestEngine

    sym = spec["instrument"]
    tf = spec["tf"]
    group = spec["group"]

    profile = load_profile(
        PROFILES_DIR / f"{profile_id}.json",
        overrides=ResearchOverrides(volume_step_fallback=0.01),
    )

    # Start date & warmup
    if sym == "BTCUSD":
        start_str, warmup = "2017-08-17", 0
    elif tf == "M15":
        start_str, warmup = "2017-01-01", 500
    else:
        start_str, warmup = "2015-01-01", 350

    data: dict[str, pd.DataFrame] = {}
    df_main = load_ohlc_parquet(resolve_parquet_path(sym, tf))
    data[sym] = _slice_with_warmup(df_main, start_str, warmup)

    # Conversion / auxiliary pairs
    if sym in ("NZDJPY", "GBPJPY", "EURJPY"):
        df_conv = load_ohlc_parquet(resolve_parquet_path("USDJPY", tf))
        data["USDJPY"] = _slice_with_warmup(df_conv, start_str, warmup)
    if group == "metals_gsr":
        df_xag = load_ohlc_parquet(resolve_parquet_path("XAGUSD", tf))
        data["XAGUSD"] = _slice_with_warmup(df_xag, start_str, warmup)

    # Swaps matching Gate 3B conventions
    swaps: dict[str, SwapRateConfig] = {}
    if sym == "BTCUSD":
        # 15% annual financing matching Gate 3B BTC report
        swaps["BTCUSD"] = SwapRateConfig(
            mode="rate_diff",
            base_rate_annual=0.0,
            quote_rate_annual=0.0,
            broker_markup_annual=0.15,
        )
    elif sym in ("NZDJPY", "GBPJPY", "EURJPY", "USDJPY", "GBPUSD"):
        try:
            df_carry = pd.read_parquet(resolve_parquet_path("CARRY_3M_DIFF", "D1"))
            sub_c = df_carry[df_carry["symbol"] == sym].sort_values("date")
            sub_dev = sub_c[
                (sub_c["date"] >= "2009-01-01") & (sub_c["date"] <= "2024-12-31")
            ]
            br = float(sub_dev["base_rate"].mean()) / 100.0 if len(sub_dev) else 0.02
            qr = float(sub_dev["quote_rate"].mean()) / 100.0 if len(sub_dev) else 0.02
            swaps[sym] = SwapRateConfig(
                mode="rate_diff",
                base_rate_annual=br,
                quote_rate_annual=qr,
                broker_markup_annual=0.015,
            )
        except Exception:
            pass

    # Instantiate strategy directly from Gate 3B / fixes
    if group == "btc":
        m_btc = _load_mod("btc_run_dev", G3B / "btc/run_dev.py")
        builder = m_btc.build(spec["fam"], tf)
        strat = builder(spec["params"])
    elif group == "metals":
        m_met = _load_mod("fix_metals_strat", G3B / "fixes/metals/strategies.py")
        strat = getattr(m_met, spec["cls"])(**spec["params"])
    elif group == "metals_gsr":
        m_met = _load_mod("fix_metals_strat", G3B / "fixes/metals/strategies.py")
        p = spec["params"]
        inner = m_met.T01MetalsTSMOM(
            target_symbol=p["target_symbol"],
            lookback=p["lookback"],
            exit_mode=p["exit_mode"],
            stop_atr_mult=p["stop_atr_mult"],
        )
        strat = m_met.GSRFilteredStrategy(
            inner=inner, target_symbol=p["target_symbol"], filter_mode=p["filter_mode"]
        )
    elif group == "fxx":
        m_fxx = _load_mod("fxx_strat", G3B / "fx-crosses/strategies.py")
        strat = getattr(m_fxx, spec["cls"])(**spec["params"])
    elif group == "fxx_carry":
        m_fxx = _load_mod("fxx_strat", G3B / "fx-crosses/strategies.py")
        df_carry = pd.read_parquet(resolve_parquet_path("CARRY_3M_DIFF", "D1"))
        sub_c = df_carry[df_carry["symbol"] == sym].sort_values("date")
        c_dates = np.array(
            [pd.Timestamp(d).to_pydatetime().toordinal() for d in sub_c["date"]],
            dtype=np.int64,
        )
        c_diffs = sub_c["diff_base_minus_quote"].to_numpy(dtype=float)
        strat = m_fxx.FxxCarryTiltStrategy(
            carry_dates_ord=c_dates, carry_diffs=c_diffs, **spec["params"]
        )
    elif group == "fxm":
        m_fxm = _load_mod("fix_fxm_strat", G3B / "fixes/fx-majors/strategies.py")
        strat = getattr(m_fxm, spec["cls"])(**spec["params"])
    elif group == "energy":
        m_eng = _load_mod("eng_strat", G3B / "energy/strategies.py")
        strat = getattr(m_eng, spec["cls"])(**spec["params"])
    else:
        raise ValueError(f"Unknown group {group}")

    # Standalone component generation uses baseline RiskConfig (portfolio risk authority enforces
    # multi-strategy max_positions / agg_open_risk / daily halt / rolling 5d+20d breaker in Stage 2)
    cfg = BacktestConfig(
        timeframe=tf,
        bars_per_year=BARS_PER_YEAR[tf],
        risk=RiskConfig(rolling_dd_breaker_enabled=False),
        costs=CostConfig(spread_stress_mult=1.0, swaps=swaps),
    )

    eng = BacktestEngine(profile=profile, config=cfg)
    res = eng.run(data=data, strategy=strat)

    # Resample equity curve to UTC daily close
    eq_idx = pd.DatetimeIndex([p.ts for p in res.equity_curve])
    eq_vals = pd.Series([p.equity_usd for p in res.equity_curve], index=eq_idx)
    eq_daily = eq_vals.resample("1D").last().dropna()
    ret_daily = eq_daily.pct_change().fillna(0.0)
    dates = [d.strftime("%Y-%m-%d") for d in ret_daily.index]
    rets = [round(float(v), 8) for v in ret_daily.values]

    # Extract exact trades (filter to target symbol in case conversion pair had none)
    trades_out = []
    for tr in res.trades:
        if tr.symbol != sym:
            continue
        risk_usd = (
            float(tr.risk_usd)
            if getattr(tr, "risk_usd", 0.0) and tr.risk_usd > 0
            else 5.0
        )
        trades_out.append(
            {
                "entry_ts": tr.entry_ts.isoformat(),
                "exit_ts": tr.exit_ts.isoformat(),
                "entry_date": tr.entry_ts.strftime("%Y-%m-%d"),
                "exit_date": tr.exit_ts.strftime("%Y-%m-%d"),
                "side": str(tr.side.value if hasattr(tr.side, "value") else tr.side),
                "risk_usd": round(risk_usd, 4),
                "net_pnl_usd": round(float(tr.net_pnl_usd), 4),
                "r_mult": round(float(tr.net_pnl_usd / risk_usd), 5),
                "costs_usd": round(
                    float(tr.spread_slippage_cost_usd + tr.commission_usd), 4
                ),
                "swap_usd": round(float(tr.swap_usd), 4),
            }
        )

    skips_total = len(res.skipped)
    dev_m = _compute_daily_metrics(dates, rets, "2019-01-01", "2024-12-31")
    ho_m = _compute_daily_metrics(dates, rets, "2025-01-01", "2026-11-12")
    dt = time.perf_counter() - t0
    print(
        f"  [{profile_id}] {spec['id']:22s} ({tf:3s}) | trades={len(trades_out):4d} skips={skips_total:4d} | dev SR={dev_m['sharpe']:+.2f} DD={dev_m['max_dd'] * 100:.1f}% | ho SR={ho_m['sharpe']:+.2f} | {dt:.1f}s",
        flush=True,
    )

    return {
        "id": spec["id"],
        "instrument": sym,
        "tf": tf,
        "profile": profile_id,
        "daily_dates": dates,
        "daily_returns": rets,
        "trades": trades_out,
        "skips_total": skips_total,
        "dev_2019_2024": dev_m,
        "ho_2025_2026_contaminated": ho_m,
    }


def generate_market_regimes() -> dict[str, Any]:
    """Compute strictly causal daily 4-state regime labels and daily B&H returns for all 9 instruments."""
    from apexbt.data import load_ohlc_parquet, resolve_parquet_path

    instruments = [
        "BTCUSD",
        "XAUUSD",
        "NZDJPY",
        "USDJPY",
        "GBPJPY",
        "EURJPY",
        "GBPUSD",
        "BRENT",
        "WTI",
    ]
    out: dict[str, Any] = {}
    for sym in instruments:
        df = load_ohlc_parquet(resolve_parquet_path(sym, "D1")).copy()
        df["ts"] = pd.to_datetime(df["ts"], utc=True)
        df = df.sort_values("ts").set_index("ts")
        close = df["close"].astype(float)
        high = df["high"].astype(float)
        low = df["low"].astype(float)

        # Daily buy-and-hold return on day t (for Benchmark B2)
        bh_ret = close.pct_change().fillna(0.0)

        # Strictly causal features for decision on day t: shifted by 1 day (uses data <= t-1)
        prev_c = close.shift(1)
        tr = pd.concat(
            [(high - low), (high - prev_c).abs(), (low - prev_c).abs()], axis=1
        ).max(axis=1)
        atr20 = tr.rolling(20, min_periods=10).mean()
        sma20 = close.rolling(20, min_periods=10).mean()
        sma60 = close.rolling(60, min_periods=20).mean()
        trend_score = (sma20 - sma60).abs() / atr20.replace(0.0, np.nan)
        trend_med = trend_score.rolling(252, min_periods=60).median()

        rv20 = bh_ret.rolling(20, min_periods=10).std()
        rv_med = rv20.rolling(252, min_periods=60).median()

        # Shift by 1 bar so regime[date] uses ONLY bars strictly before date
        is_trend = (trend_score > trend_med).shift(1, fill_value=False)
        is_hvol = (rv20 > rv_med).shift(1, fill_value=False)

        labels = []
        for tr_f, hv_f in zip(is_trend.values, is_hvol.values):
            t_s = "TREND" if tr_f else "RANGE"
            v_s = "HIGHVOL" if hv_f else "LOWVOL"
            labels.append(f"{t_s}_{v_s}")

        dates = [d.strftime("%Y-%m-%d") for d in df.index]
        out[sym] = {
            "dates": dates,
            "bh_returns": [round(float(v), 8) for v in bh_ret.values],
            "regimes_causal": labels,
        }
    return out


def main() -> None:
    RES_DIR.mkdir(parents=True, exist_ok=True)
    t_all = time.perf_counter()

    print("=== Generating strictly causal market regimes & B&H returns ===", flush=True)
    regimes = generate_market_regimes()
    (RES_DIR / "market_regimes.json").write_text(json.dumps(regimes), encoding="utf-8")
    print(f"Saved market_regimes.json ({len(regimes)} instruments)", flush=True)

    for profile_id, cands, fname in [
        ("exness-standard-cent", CANDIDATES_CENT, "components_cent.json"),
        ("exness-standard", CANDIDATES_STANDARD, "components_standard.json"),
    ]:
        print(
            f"=== Running {len(cands)} candidates on {profile_id} (max_workers=2) ===",
            flush=True,
        )
        tasks = [(c, profile_id) for c in cands]
        with ProcessPoolExecutor(max_workers=2) as ex:
            results = list(ex.map(run_candidate, tasks))
        payload = {"profile": profile_id, "candidates": {r["id"]: r for r in results}}
        (RES_DIR / fname).write_text(json.dumps(payload), encoding="utf-8")
        print(f"Saved {fname} ({len(results)} candidates)", flush=True)

    print(f"=== Stage 1 complete in {time.perf_counter() - t_all:.1f}s ===", flush=True)


if __name__ == "__main__":
    main()
