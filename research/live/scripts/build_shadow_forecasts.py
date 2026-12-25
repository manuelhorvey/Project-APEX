"""Pre-register 30/60/90-day shadow forecast bands for the P1-P3 candidates and the portfolio.

Follows the T09 BTC method in ``build_forecasts.py`` exactly:

* development out-of-sample daily returns only (through 2024-12-31; the 2025-2026 holdout is
  never loaded into the bootstrap);
* daily equity = last equity of each UTC calendar day, forward-filled; daily returns = pct change;
* trades and wins are counted on their exit day;
* moving block bootstrap, 10,000 draws, 5-day blocks, ``numpy`` Generator seed 20261225,
  re-seeded per config so each band is independent of evaluation order.

Each candidate's development OOS series is regenerated with the committed Gate 3B code and the
original agent's own development protocol, and the reported development OOS Sharpe is checked.
The portfolio uses the Gate 3C selection study's M6 (equal-weight) portfolio simulation.

Usage (from research/live)::

    APEX_DATA_ROOT=/workspace/apex-research/gate3/data \
    APEX_PROFILES_DIR=<repo>/research/brokers/profiles \
    uv run python scripts/build_shadow_forecasts.py
"""

from __future__ import annotations

import argparse
import importlib.util
import json
import subprocess
import sys
from dataclasses import replace
from datetime import UTC, datetime
from pathlib import Path
from types import ModuleType
from typing import Any, cast

import numpy as np
import pandas as pd
from apexbt.broker import load_profile
from apexbt.config import ResearchOverrides, RiskConfig, RollingDrawdownWindow
from apexbt.data import load_universe
from apexbt.engine import BacktestEngine

REPO_ROOT = Path(__file__).resolve().parents[3]
G3B = REPO_ROOT / "research" / "gate3b"
G3C = REPO_ROOT / "research" / "gate3c" / "selection"
DEFAULT_OUT_DIR = Path(__file__).resolve().parents[1] / "forecasts"
OUT_STEM = "shadow_candidates_p1_p3_forecast"

DEV_END = pd.Timestamp("2024-12-31T23:59:59Z")
HOLDOUT = pd.Timestamp("2025-01-01T00:00:00Z")
N_BOOT = 10_000
BLOCK_LEN = 5
SEED = 20261225
HORIZONS = (30, 60, 90)


def _load_mod(name: str, path: Path) -> ModuleType:
    """Load a research module by file path under a unique module name."""
    spec = importlib.util.spec_from_file_location(name, path)
    if spec is None or spec.loader is None:
        raise ImportError(f"cannot load {path}")
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


def _git_sha(rel_path: str) -> str:
    """Last commit that touched ``rel_path`` (full SHA)."""
    out = subprocess.run(
        ["git", "log", "-1", "--format=%H", "--", rel_path],
        cwd=REPO_ROOT,
        check=True,
        capture_output=True,
        text=True,
    )
    return out.stdout.strip()


def _code_ref(*rel_paths: str) -> list[dict[str, str]]:
    return [{"path": p, "git_sha": _git_sha(p)} for p in rel_paths]


# ---------------------------------------------------------------------------------------------
# Bootstrap (identical to build_forecasts.py)
# ---------------------------------------------------------------------------------------------
def _quantiles(arr: np.ndarray) -> dict[str, float]:
    if len(arr) == 0:
        return {"mean": 0.0, "std": 0.0, "p05": 0.0, "p25": 0.0, "p50": 0.0, "p75": 0.0, "p95": 0.0}
    return {
        "mean": round(float(np.mean(arr)), 4),
        "std": round(float(np.std(arr, ddof=1)) if len(arr) > 1 else 0.0, 4),
        "p05": round(float(np.percentile(arr, 5)), 4),
        "p25": round(float(np.percentile(arr, 25)), 4),
        "p50": round(float(np.percentile(arr, 50)), 4),
        "p75": round(float(np.percentile(arr, 75)), 4),
        "p95": round(float(np.percentile(arr, 95)), 4),
    }


def _block_bootstrap_horizon(
    *,
    daily_returns: np.ndarray,
    daily_trade_counts: np.ndarray,
    daily_win_counts: np.ndarray,
    horizon_days: int,
    block_len: int,
    n_boot: int,
    rng: np.random.Generator,
) -> dict[str, dict[str, float]]:
    n = len(daily_returns)
    if n < block_len:
        raise ValueError(f"Insufficient OOS days ({n}) for block length {block_len}")
    n_blocks = int(np.ceil(horizon_days / block_len))
    max_start = n - block_len

    ret_samples = np.empty(n_boot, dtype=np.float64)
    dd_samples = np.empty(n_boot, dtype=np.float64)
    trades_samples = np.empty(n_boot, dtype=np.float64)
    win_rate_samples: list[float] = []

    for i in range(n_boot):
        starts = rng.integers(0, max_start + 1, size=n_blocks)
        idx = np.concatenate([np.arange(s, s + block_len) for s in starts])[:horizon_days]

        r = daily_returns[idx]
        eq = np.cumprod(1.0 + r)
        ret_samples[i] = (eq[-1] - 1.0) * 100.0
        peaks = np.maximum.accumulate(np.concatenate(([1.0], eq)))
        dds = (peaks[1:] - eq) / peaks[1:]
        dd_samples[i] = float(np.max(dds)) * 100.0 if len(dds) > 0 else 0.0

        tc = float(np.sum(daily_trade_counts[idx]))
        wc = float(np.sum(daily_win_counts[idx]))
        trades_samples[i] = tc
        if tc > 0.0:
            win_rate_samples.append((wc / tc) * 100.0)

    return {
        "return_pct": _quantiles(ret_samples),
        "max_dd_pct": _quantiles(dd_samples),
        "trade_count": _quantiles(trades_samples),
        "win_rate_pct": _quantiles(np.asarray(win_rate_samples, dtype=np.float64)),
    }


def _daily_series(
    eq_ts: list[Any], eq_vals: list[float], trades: list[tuple[Any, float]]
) -> tuple[pd.DatetimeIndex, np.ndarray, np.ndarray, np.ndarray]:
    """Daily returns and per-day trade/win counts, as in build_forecasts.py."""
    eq = pd.Series(eq_vals, index=pd.DatetimeIndex(pd.to_datetime(eq_ts, utc=True)))
    daily_eq = eq.resample("1D").last().ffill()
    daily_ret = daily_eq.pct_change().fillna(0.0).to_numpy(dtype=np.float64)
    day_index = pd.DatetimeIndex(daily_eq.index).normalize()
    trade_counts = np.zeros(len(day_index), dtype=np.float64)
    win_counts = np.zeros(len(day_index), dtype=np.float64)
    day_pos = {d: i for i, d in enumerate(day_index)}
    for exit_ts, pnl in trades:
        pos = day_pos.get(pd.Timestamp(exit_ts).tz_convert("UTC").normalize())
        if pos is not None:
            trade_counts[pos] += 1.0
            if pnl > 0.0:
                win_counts[pos] += 1.0
    return day_index, daily_ret, trade_counts, win_counts


def _bootstrap_all(
    daily_ret: np.ndarray, tc: np.ndarray, wc: np.ndarray, n_boot: int, block_len: int, seed: int
) -> dict[str, Any]:
    rng = np.random.default_rng(seed)
    return {
        f"{h}d": _block_bootstrap_horizon(
            daily_returns=daily_ret,
            daily_trade_counts=tc,
            daily_win_counts=wc,
            horizon_days=h,
            block_len=block_len,
            n_boot=n_boot,
            rng=rng,
        )
        for h in HORIZONS
    }


def _summary(
    daily_ret: np.ndarray, tc: np.ndarray, wc: np.ndarray, reported: dict[str, Any]
) -> dict[str, Any]:
    eq = np.cumprod(1.0 + daily_ret)
    peak = np.maximum.accumulate(np.concatenate(([1.0], eq)))[1:]
    trades = int(tc.sum())
    out = dict(reported)
    out.update(
        {
            "daily_total_return_pct": round(float(eq[-1] - 1.0) * 100.0, 4),
            "daily_max_dd_pct": round(float(np.max((peak - eq) / peak)) * 100.0, 4),
            "trades_counted_on_exit_day": trades,
            "win_rate_pct": round(float(wc.sum() / trades) * 100.0, 4) if trades else 0.0,
        }
    )
    return out


# ---------------------------------------------------------------------------------------------
# Candidate regeneration (each uses the original agent's development protocol)
# ---------------------------------------------------------------------------------------------
Series = tuple[list[Any], list[float], list[tuple[Any, float]], dict[str, Any]]


def gen_nzdjpy_sqz() -> Series:
    sys.path.insert(0, str(G3B / "fx-crosses"))
    r = _load_mod("fxx_runner", G3B / "fx-crosses" / "runner.py")
    s = sys.modules["strategies"]
    sym, tf, conv = "NZDJPY", "H4", "USDJPY"
    carry = pd.read_parquet(r.resolve_parquet_path("CARRY_3M_DIFF", "D1"))
    sub = carry[carry["symbol"] == sym].sort_values("date")
    dev = sub[(sub["date"] >= "2009-01-01") & (sub["date"] <= "2024-12-31")]
    base_rate = float(dev["base_rate"].mean()) / 100.0
    quote_rate = float(dev["quote_rate"].mean()) / 100.0
    prof = load_profile(
        r.PROFILES["exness-standard"], overrides=ResearchOverrides(volume_step_fallback=0.01)
    )
    df_x = r.load_ohlc_parquet(r.resolve_parquet_path(sym, tf))
    df_c = r.load_ohlc_parquet(r.resolve_parquet_path(conv, tf))
    dev_start, oos_start, _folds, warm = r.get_dev_and_folds(tf)
    data = {
        sym: r.slice_with_warmup(df_x, dev_start, "2025-01-01", warm),
        conv: r.slice_with_warmup(df_c, dev_start, "2025-01-01", warm),
    }
    eng = BacktestEngine(prof, r.make_bt_config(tf, sym, base_rate, quote_rate))
    strat = s.FxxVolSqueezeStrategy(pct_win=60, bo_n=10, exit_mode="fixed_2p5r", stop_atr_mult=1.5)
    res = eng.run(
        data,
        s.WarmupGatedStrategy(strat, sym, pd.Timestamp(dev_start, tz="UTC").to_pydatetime()),
        run_id="forecast_nzdjpy_sqz",
    )
    t0 = pd.Timestamp(oos_start, tz="UTC").to_pydatetime()
    t1 = HOLDOUT.to_pydatetime()
    m, _, _, _ = r.metrics_from_window(res, t0, t1, r.BARS_PER_YEAR[tf])
    pts = [p for p in res.equity_curve if t0 <= p.ts < t1]
    trades = [(t.exit_ts, float(t.net_pnl_usd)) for t in res.trades if t0 <= t.entry_ts < t1]
    rep = {
        "reported_dev_oos_sharpe": 0.4679,
        "reproduced_dev_oos_sharpe": float(m["sharpe"]),
        "reported_trades": 243,
        "reproduced_trades": int(m["trade_count"]),
        "reported_source": "research/gate3b/fx-crosses/results/NZDJPY.json (Standard H4)",
        "sharpe_basis": "H4 bar returns, annualised sqrt(252*6), as in fx-crosses/runner.py",
    }
    return [p.ts for p in pts], [p.equity_usd for p in pts], trades, rep


def gen_xau_t09() -> Series:
    # Earlier candidates load fx-crosses/strategies.py as "strategies"; drop it so metals
    # imports its own strategies module.
    while str(G3B / "fx-crosses") in sys.path:
        sys.path.remove(str(G3B / "fx-crosses"))
    sys.modules.pop("strategies", None)
    sys.modules.pop("common", None)
    sys.path.insert(0, str(G3B / "metals"))
    c = _load_mod("common", G3B / "metals" / "common.py")
    d = _load_mod("metals_disc", G3B / "metals" / "run_discovery.py")
    tf = "H4"
    full = c.load_metals_data(["XAUUSD"], tf, start_utc=c.WF_CONFIGS[tf]["dev_start"])
    df = full["XAUUSD"]
    df = df[df["ts"] < c.HOLDOUT_START_TS].reset_index(drop=True)
    blocks, k_is = d.build_blocks(df, tf)
    spec = {
        "family": "T09_DONCHIAN",
        "config_id": "T09_20_10_atr_trail",
        "params": {"channels": [[20, 10]], "exit_mode": "atr_trail", "stop_atr_mult": 2.0},
    }
    ev = d.eval_config_on_blocks(
        symbol="XAUUSD",
        timeframe=tf,
        profile_name="exness-standard-cent",
        spec=spec,
        data={"XAUUSD": df},
        blocks=blocks,
        k_is=k_is,
    )
    m = ev["oos_metrics"]
    eq = ev["stitched_eq"]
    trades: list[tuple[Any, float]] = []
    for b in ev["oos_block_results"]:
        trades.extend((t.exit_ts, float(t.net_pnl_usd)) for t in b.trades)
    rep = {
        "reported_dev_oos_sharpe": 0.4722,
        "reproduced_dev_oos_sharpe": round(float(m["sharpe"]), 4),
        "reported_trades": 865,
        "reproduced_trades": int(m["trade_count"]),
        "reported_source": "research/gate3b/metals/results/XAUUSD.json (Cent H4 nomination)",
        "sharpe_basis": "stitched block walk-forward OOS (1512-bar blocks), apexbt metrics",
        "oos_start": str(blocks[k_is][0]),
    }
    return [p.ts for p in eq], [p.equity_usd for p in eq], trades, rep


def _gen_btc(
    family: str, reported_sharpe: float, reported_trades: int
) -> tuple[Series, dict[str, Any]]:
    sys.path.insert(0, str(G3B / "btc"))
    h = _load_mod("holdout_eval", G3B / "btc" / "holdout_eval.py")
    r = sys.modules["run_dev"]
    p = sys.modules["post"]
    noms = json.loads((G3B / "btc" / "results" / "nominations.json").read_text())
    nom = next(n for n in noms["nominations"]["cent_swing"] if n["family"] == family)
    cfg = nom["modal_cfg"]
    df = load_universe(["BTCUSD"], "H4")["BTCUSD"]
    df = df[df.ts < r.HOLDOUT].reset_index(drop=True)
    build = r.build(family, "H4")
    eq, tr, _sk = p.run_fixed_wf("H4", "cent", lambda: build(cfg), data=df)
    m = h.stats(eq, tr, _sk)
    rep = {
        "reported_dev_oos_sharpe": reported_sharpe,
        "reproduced_dev_oos_sharpe": round(float(m["sharpe"]), 4),
        "reported_trades": reported_trades,
        "reproduced_trades": int(m["trades"]),
        "reported_source": (
            "research/gate3b/btc/results/holdout_results.json dev_fixed.base "
            "(fixed modal config, 15% financing)"
        ),
        "sharpe_basis": "daily returns, annualised sqrt(365), as in btc/run_dev.py perf()",
        "walk_forward_fold_selected_dev_oos_sharpe": round(float(nom["sharpe"]), 4),
    }
    trades = [(t.exit_ts, float(t.net_pnl_usd)) for t in tr]
    return (list(eq.index), [float(v) for v in eq.values], trades, rep), cfg


def gen_btc_roc() -> tuple[Series, dict[str, Any]]:
    return _gen_btc("ROC_EXITS", 1.4109, 250)


def gen_btc_volexp() -> tuple[Series, dict[str, Any]]:
    return _gen_btc("VOLEXP_EXITS", 1.8242, 65)


def _gen_usdjpy(
    pid: str, kw: dict[str, Any], breaker_20d: bool, reported: float, trades_rep: int
) -> Series:
    from apexbt.metrics import compute_metrics

    code = G3B / "fx-majors" / "code"
    sys.path.insert(0, str(code))
    dl = _load_mod("data_loader", code / "data_loader.py")
    fixed = _load_mod("strategies_fixed_fx", G3B / "fixes" / "fx-majors" / "strategies.py")
    tf = "M15"
    df = dl.load_symbol_df("USDJPY", tf, "2020-01-01", "2025-01-01")
    dev = json.loads((G3B / "fx-majors" / "results" / "USDJPY_M15_dev.json").read_text())
    oos_start = dev["profiles"]["exness-standard-cent"]["wf_selection_oos"]["oos_start"]
    oos_ts = pd.Timestamp(oos_start, tz="UTC")
    idx = int(df["ts"].searchsorted(oos_ts))
    df_oos = df.iloc[max(0, idx - 300) :].reset_index(drop=True)
    cfg = dl.make_backtest_config("USDJPY", tf)
    if breaker_20d:
        cfg = replace(
            cfg,
            risk=RiskConfig(
                rolling_dd_breaker_enabled=True,
                rolling_dd_windows=(RollingDrawdownWindow(20, 0.06),),
            ),
        )
    profiles = dl.load_exness_profiles()
    res = BacktestEngine(profiles[pid], cfg).run(
        {"USDJPY": df_oos}, fixed.FX_SessionORB(**kw), run_id="forecast_usdjpy"
    )
    eq = [p for p in res.equity_curve if pd.Timestamp(p.ts) >= oos_ts]
    tr = [t for t in res.trades if pd.Timestamp(t.entry_ts) >= oos_ts]
    m = compute_metrics(
        equity_curve=eq,
        trades=tr,
        skipped=[],
        initial_equity=500.0,
        bars_per_year=dl.BARS_PER_YEAR[tf],
    )
    rep = {
        "reported_dev_oos_sharpe": reported,
        "reproduced_dev_oos_sharpe": round(float(m["sharpe"]), 4),
        "reported_trades": trades_rep,
        "reproduced_trades": int(m["trade_count"]),
        "reported_source": "research/gate3b/fixes/REPORT.md section 4",
        "sharpe_basis": "apexbt compute_metrics on M15 equity from OOS start",
        "oos_start": str(oos_start),
    }
    trades = [(t.exit_ts, float(t.net_pnl_usd)) for t in tr]
    return [p.ts for p in eq], [p.equity_usd for p in eq], trades, rep


def gen_usdjpy_london() -> Series:
    return _gen_usdjpy(
        "exness-standard-cent",
        dict(
            session_name="ORB_LONDON",
            range_start_h=7,
            range_end_h=8,
            entry_end_h=12,
            flat_h=17,
            exit_mode="time_stop",
        ),
        True,
        1.48,
        557,
    )


def gen_usdjpy_asian() -> Series:
    return _gen_usdjpy(
        "exness-standard",
        dict(
            session_name="ORB_ASIAN",
            range_start_h=0,
            range_end_h=6,
            entry_end_h=11,
            flat_h=17,
            exit_mode="time_stop",
        ),
        False,
        0.71,
        464,
    )


# ---------------------------------------------------------------------------------------------
# Portfolio: Gate 3C M6 equal-weight simulation on the four shadow slots
# ---------------------------------------------------------------------------------------------
PORTFOLIO_SLOTS = [
    ("BTC_T09_H4_STOP3", "exness-standard-cent"),
    ("XAU_T09_H4", "exness-standard-cent"),
    ("NZDJPY_SQZ_H4", "exness-standard"),
    ("BTC_ROC_EXITS_H4", "exness-standard-cent"),
]


def gen_portfolio(btc_t09_stop: float) -> tuple[Series, dict[str, Any]]:
    """Equal-weight (M6) portfolio via the Gate 3C stage-2 simulation, development only."""
    s1 = _load_mod("g3c_stage1", G3C / "stage1_generate_components.py")
    s2 = _load_mod("g3c_stage2", G3C / "stage2_selection_engine.py")

    # Components are generated exactly as in Gate 3C stage 1 (full history). Strategies are
    # causal, and the development daily returns are bit-identical whether or not bars after
    # 2024-12-31 are present (checked); truncating instead force-closes positions still open at
    # the cutoff. Only dates <= 2024-12-31 are kept below, and the simulation stops there.
    cent = {c["id"]: c for c in s1.CANDIDATES_CENT}
    std = {c["id"]: c for c in s1.CANDIDATES_STANDARD}
    comps: dict[str, dict[str, Any]] = {}
    slot_dev: dict[str, Any] = {}
    for cid, pid in PORTFOLIO_SLOTS:
        if cid == "BTC_T09_H4_STOP3":
            base = cent["BTC_T09_H4"]
            spec = {**base, "params": {**base["params"], "stop_atr_mult": btc_t09_stop}}
        else:
            spec = dict(cent[cid] if pid == "exness-standard-cent" else std[cid])
        out = s1.run_candidate((spec, pid))
        keep = [i for i, d in enumerate(out["daily_dates"]) if d <= "2024-12-31"]
        out["daily_dates"] = [out["daily_dates"][i] for i in keep]
        out["daily_returns"] = [out["daily_returns"][i] for i in keep]
        out["trades"] = [t for t in out["trades"] if t["entry_date"] <= "2024-12-31"]
        comps[cid] = out
        slot_dev[cid] = {
            "profile": pid,
            "params": {
                k: list(v) if isinstance(v, tuple) else v for k, v in spec["params"].items()
            },
            "standalone_dev_2019_2024": out["dev_2019_2024"],
        }

    ser = {cid: pd.Series(c["daily_returns"], index=c["daily_dates"]) for cid, c in comps.items()}
    ret_df = pd.DataFrame(ser).sort_index()
    ret_df = ret_df[ret_df.index <= "2024-12-31"]
    sim = simulate_m6(s2, comps, ret_df)
    dates = [d for d in sim["dates"] if "2019-01-01" <= d <= "2024-12-31"]
    rets = np.asarray(
        [
            r
            for d, r in zip(sim["dates"], sim["daily_returns"], strict=True)
            if "2019-01-01" <= d <= "2024-12-31"
        ],
        dtype=float,
    )
    eq_vals = list(500.0 * np.cumprod(1.0 + rets))
    executed = [
        t for t in sim["executed_trades"] if "2019-01-01" <= t["entry_date"] <= "2024-12-31"
    ]
    trades = [(pd.Timestamp(t["exit_date"], tz="UTC"), float(t["pnl_usd"])) for t in executed]
    dev_m = sim["dev_metrics"]
    rep = {
        "dev_oos_sharpe": dev_m["sharpe"],
        "dev_oos_total_return_pct": round(dev_m["total_return"] * 100.0, 4),
        "dev_oos_max_dd_pct": round(dev_m["max_dd"] * 100.0, 4),
        "dev_oos_trades_by_entry": dev_m["trades"],
        "skipped_by_risk_limits": sim["skipped_risk"],
        "slots": slot_dev,
        "btc_t09_stop_atr_mult": btc_t09_stop,
        "sharpe_basis": "daily returns, annualised sqrt(252), as in gate3c stage2",
    }
    ts = [pd.Timestamp(d, tz="UTC") for d in dates]
    return (ts, eq_vals, trades, rep), sim


def simulate_m6(
    s2: ModuleType, components: dict[str, dict[str, Any]], ret_df: pd.DataFrame
) -> dict[str, Any]:
    """Copy of gate3c stage2 ``simulate_portfolio`` for M6_EQUAL_WEIGHT, returning trades.

    Logic is unchanged (quarterly equal weights, 0.5% slot risk, owner limits of 1% per trade,
    4 concurrent positions, 2% aggregate open risk, 2.5% daily halt, rolling 5d 4% / 20d 6%
    breaker halting new entries). The only addition is returning the executed-trade list.
    """
    from collections import defaultdict

    all_dates = [d for d in ret_df.index if s2.DEV_START <= d <= "2024-12-31"]
    instruments = sorted({c["instrument"] for c in components.values()})
    inst_to_cands: dict[str, list[str]] = {inst: [] for inst in instruments}
    for cid, c in components.items():
        inst_to_cands[c["instrument"]].append(cid)
    for inst in instruments:
        inst_to_cands[inst].sort()

    trades_by_entry: dict[str, list[tuple[str, dict[str, Any]]]] = defaultdict(list)
    for cid, c in components.items():
        for tr in c["trades"]:
            if s2.DEV_START <= tr["entry_date"] <= "2024-12-31":
                trades_by_entry[tr["entry_date"]].append((cid, tr))

    q_dates = set(s2.quarterly_dates(all_dates, s2.DEV_START, "2024-12-31"))
    equity = 500.0
    eq_history: list[tuple[str, float]] = []
    daily_rets: list[float] = []
    cur_weights: dict[str, float] = {}
    cur_exp_sr: dict[str, float] = {}
    prev_choice: dict[str, str] = {inst: "NO_TRADE" for inst in instruments}
    open_pos: list[dict[str, Any]] = []
    executed_trades: list[dict[str, Any]] = []
    skipped_risk = 0

    for d in all_dates:
        if d in q_dates:
            new_w, new_sr, new_choice = s2.select_weights(
                method="M6_EQUAL_WEIGHT",
                decision_date=d,
                instruments=instruments,
                inst_to_cands=inst_to_cands,
                ret_df=ret_df,
                regime_map={},
                prev_choice=prev_choice,
                hysteresis=0.15,
                seed=42,
            )
            prev_choice = dict(new_choice)
            cur_weights = new_w
            cur_exp_sr = new_sr

        day_start_eq = equity
        breaker_halted = False
        if len(eq_history) >= 2:
            d_ts = pd.Timestamp(d)
            peak_5 = day_start_eq
            peak_20 = day_start_eq
            for prev_d, prev_eq in reversed(eq_history[-25:]):
                delta = (d_ts - pd.Timestamp(prev_d)).days
                if delta <= 5 and prev_eq > peak_5:
                    peak_5 = prev_eq
                if delta <= 20:
                    if prev_eq > peak_20:
                        peak_20 = prev_eq
                else:
                    break
            dd5 = (peak_5 - day_start_eq) / peak_5 if peak_5 > 0 else 0.0
            dd20 = (peak_20 - day_start_eq) / peak_20 if peak_20 > 0 else 0.0
            if dd5 >= 0.04 or dd20 >= 0.06:
                breaker_halted = True

        day_entries = trades_by_entry.get(d, [])
        if day_entries and cur_weights and not breaker_halted:
            active_entries = [
                (cid, tr) for cid, tr in day_entries if cur_weights.get(cid, 0.0) > 0.0
            ]
            active_entries.sort(key=lambda x: (-cur_exp_sr.get(x[0], 0.0), x[1]["entry_ts"], x[0]))
            n_pos_w = sum(1 for v in cur_weights.values() if v > 0.0)
            mean_w = (sum(cur_weights.values()) / n_pos_w) if n_pos_w > 0 else 1.0
            for cid, tr in active_entries:
                if day_start_eq > 0 and (day_start_eq - equity) / day_start_eq >= 0.025:
                    skipped_risk += 1
                    continue
                if len(open_pos) >= 4:
                    skipped_risk += 1
                    continue
                w = cur_weights[cid]
                if n_pos_w == 1:
                    r_req = min(0.01, 0.01 * w)
                else:
                    r_req = min(0.01, 0.005 * (w / max(mean_w, 1e-9)))
                open_risk = sum(p["risk_frac"] for p in open_pos)
                room = 0.02 - open_risk
                if room < 0.001:
                    skipped_risk += 1
                    continue
                r_alloc = min(r_req, room)
                open_pos.append(
                    {
                        "cid": cid,
                        "entry_date": d,
                        "exit_date": tr["exit_date"],
                        "risk_frac": r_alloc,
                        "entry_eq": equity,
                        "r_mult": tr["r_mult"],
                        "booked_pnl": 0.0,
                    }
                )

        still_open: list[dict[str, Any]] = []
        day_pnl = 0.0
        for p in open_pos:
            cid = p["cid"]
            if d >= p["exit_date"]:
                target_pnl = p["entry_eq"] * p["risk_frac"] * p["r_mult"]
                rem_pnl = target_pnl - p["booked_pnl"]
                day_pnl += rem_pnl
                executed_trades.append(
                    {
                        "cid": cid,
                        "entry_date": p["entry_date"],
                        "exit_date": d,
                        "risk_frac": round(p["risk_frac"], 5),
                        "pnl_usd": round(target_pnl, 4),
                    }
                )
            else:
                r_c = (
                    float(cast(float, ret_df.at[d, cid]))
                    if (cid in ret_df.columns and not pd.isna(ret_df.at[d, cid]))
                    else 0.0
                )
                mtm = p["entry_eq"] * r_c * (p["risk_frac"] / 0.01)
                p["booked_pnl"] += mtm
                day_pnl += mtm
                still_open.append(p)
        open_pos = still_open

        equity = max(1.0, equity + day_pnl)
        day_ret = (equity - day_start_eq) / day_start_eq if day_start_eq > 0 else 0.0
        daily_rets.append(day_ret)
        eq_history.append((d, equity))

    dev_metrics = s2._period_metrics(
        all_dates, np.array(daily_rets, dtype=float), executed_trades, s2.DEV_START, s2.DEV_END
    )
    return {
        "dates": all_dates,
        "daily_returns": [round(float(x), 8) for x in daily_rets],
        "executed_trades": executed_trades,
        "skipped_risk": skipped_risk,
        "dev_metrics": dev_metrics,
    }


DISABLE_CONDITIONS: dict[str, Any] = {
    "horizon_selection": (
        "Compare against the 30d bands while < 45 days have elapsed, the 60d bands from 45 to "
        "< 75 days, and the 90d bands from 75 days (same rule as apexlive.monitor)."
    ),
    "rules": [
        {
            "code": "DRAWDOWN_BREACH",
            "severity": "CRITICAL",
            "condition": "Realised max drawdown since shadow start exceeds the horizon max_dd p95.",
            "action": "Disable new entries for this candidate/portfolio pending review.",
        },
        {
            "code": "RETURN_DEGRADATION",
            "severity": "WARN",
            "condition": (
                "After >= 30 elapsed days, realised return is below the horizon return p05."
            ),
            "action": (
                "Flag. If still below p05 at the next horizon check (60d/90d), disable the "
                "candidate pending review."
            ),
        },
        {
            "code": "TRADE_FREQ_ANOMALY",
            "severity": "WARN",
            "condition": (
                "After >= 30 elapsed days, realised closed-trade count is outside the horizon "
                "trade_count [p05, p95]."
            ),
            "action": (
                "Flag and check the live implementation matches the registered code/params; "
                "disable if the mismatch is caused by an implementation or feed difference."
            ),
        },
        {
            "code": "WIN_RATE_ANOMALY",
            "severity": "INFO",
            "condition": (
                "After >= 30 elapsed days and >= 10 closed trades, realised win rate is outside "
                "the horizon win_rate [p05, p95]."
            ),
            "action": "Record only; not a disable trigger on its own.",
        },
        {
            "code": "ROLLING_DD_BREAKER",
            "severity": "RISK",
            "condition": (
                "Portfolio (or any candidate run with the breaker) loses >= 4% over 5 calendar "
                "days or >= 6% over 20 calendar days."
            ),
            "action": "Halt new entries until the rolling drawdown recovers (proposed defaults).",
        },
        {
            "code": "OWNER_DAILY_LIMIT",
            "severity": "RISK",
            "condition": "Equity falls >= 2.5% from the day's starting equity (22:00 UTC reset).",
            "action": "Halt new entries for the rest of the trading day (owner limit).",
        },
        {
            "code": "FEED_STALENESS",
            "severity": "CRITICAL",
            "condition": "No closed bar received within 2.5x the timeframe bar duration.",
            "action": "Suspend decisions for the affected feed until it recovers.",
        },
        {
            "code": "LEDGER_INVALID",
            "severity": "CRITICAL",
            "condition": "Hash-chain verification of the shadow ledger fails.",
            "action": "Stop the shadow run for that ledger and investigate.",
        },
    ],
}


def _config_entry(
    *,
    series: Series,
    meta: dict[str, Any],
    n_boot: int,
    block_len: int,
    seed: int,
) -> dict[str, Any]:
    ts, vals, trades, rep = series
    days, daily_ret, tc, wc = _daily_series(ts, vals, trades)
    horizons = _bootstrap_all(daily_ret, tc, wc, n_boot, block_len, seed)
    entry = dict(meta)
    entry.update(
        {
            "oos_window": {
                "start": days[0].isoformat(),
                "end": days[-1].isoformat(),
                "calendar_days": int(len(days)),
            },
            "oos_summary": _summary(daily_ret, tc, wc, rep),
            "bootstrap_seed": seed,
            "horizons": horizons,
        }
    )
    return entry


def build(n_boot: int, block_len: int, seed: int) -> dict[str, Any]:
    harness_sha = _git_sha("research/gate3/harness/src")
    configs: dict[str, Any] = {}

    configs["P1_NZDJPY_SQZ_H4_STD"] = _config_entry(
        series=gen_nzdjpy_sqz(),
        meta={
            "priority": "P1",
            "symbol": "NZDJPY",
            "timeframe": "H4",
            "profile_id": "exness-standard",
            "strategy_id": "SQZ_p60_fixed_2p5r",
            "params": {
                "pct_win": 60,
                "bo_n": 10,
                "squeeze_percentile": 25.0,
                "exit_mode": "fixed_2p5r",
                "stop_atr_mult": 1.5,
                "target_r": 2.5,
            },
            "protocol": (
                "fx-crosses/runner.py: continuous run from 2009-01-01 (350 warmup bars), "
                "signals gated before 2009-01-01, fixed-config OOS metrics on 2013-01-01 to "
                "2024-12-31; swap = dev mean rate differential + 1.5% markup."
            ),
            "risk": "apexbt RiskConfig defaults (1% risk/trade, owner limits), breaker off",
            "code": _code_ref(
                "research/gate3b/fx-crosses/strategies.py",
                "research/gate3b/fx-crosses/runner.py",
            ),
        },
        n_boot=n_boot,
        block_len=block_len,
        seed=seed,
    )

    configs["P1_XAUUSD_T09_H4_CENT"] = _config_entry(
        series=gen_xau_t09(),
        meta={
            "priority": "P1",
            "symbol": "XAUUSD",
            "timeframe": "H4",
            "profile_id": "exness-standard-cent",
            "strategy_id": "T09_20_10_atr_trail",
            "params": {"channels": [[20, 10]], "exit_mode": "atr_trail", "stop_atr_mult": 2.0},
            "protocol": (
                "metals/run_discovery.py: non-overlapping block walk-forward, 1512-bar H4 "
                "blocks, first 2 blocks in-sample, OOS blocks stitched (equity resets to $500 "
                "each block), OOS 2011-06-17 to 2024-12-31; swap markup 1.5%."
            ),
            "risk": "apexbt RiskConfig defaults (1% risk/trade, owner limits), breaker off",
            "code": _code_ref(
                "research/gate3b/metals/strategies.py",
                "research/gate3b/metals/run_discovery.py",
                "research/gate3b/metals/common.py",
            ),
        },
        n_boot=n_boot,
        block_len=block_len,
        seed=seed,
    )

    for cid, family, gen, prio in (
        ("P2_BTCUSD_ROC_H4_CENT", "ROC_EXITS", gen_btc_roc, "P2"),
        ("P3_BTCUSD_VOLEXP_H4_CENT", "VOLEXP_EXITS", gen_btc_volexp, "P3"),
    ):
        series, cfg = gen()
        configs[cid] = _config_entry(
            series=series,
            meta={
                "priority": prio,
                "symbol": "BTCUSD",
                "timeframe": "H4",
                "profile_id": "exness-standard-cent",
                "strategy_id": family,
                "params": cfg,
                "params_source": (
                    "modal in-sample-selected config across the development folds, "
                    "research/gate3b/btc/NOMINATION_RULE.md rule 4 and results/nominations.json"
                ),
                "protocol": (
                    "btc/post.py run_fixed_wf: fixed modal config run on each walk-forward OOS "
                    "fold (350 warmup bars, state warmed causally), folds stitched; 15% annual "
                    "financing. Last fold ends 2024-08-17 (an incomplete trailing fold is not "
                    "formed), as in the reported result."
                ),
                "risk": "apexbt RiskConfig defaults (1% risk/trade, owner limits), breaker off",
                "code": _code_ref(
                    "research/gate3b/btc/strategies_btc.py",
                    "research/gate3b/btc/run_dev.py",
                    "research/gate3b/btc/post.py",
                ),
            },
            n_boot=n_boot,
            block_len=block_len,
            seed=seed,
        )

    configs["P3_USDJPY_ORBLON_M15_CENT_DSTFIX_BRK20"] = _config_entry(
        series=gen_usdjpy_london(),
        meta={
            "priority": "P3",
            "symbol": "USDJPY",
            "timeframe": "M15",
            "profile_id": "exness-standard-cent",
            "strategy_id": "ORBLON_7_8_time_stop",
            "strategy_version": "DST-fixed (fixes/fx-majors/strategies.py)",
            "params": {
                "session_name": "ORB_LONDON",
                "range_start_h": 7,
                "range_end_h": 8,
                "entry_end_h": 12,
                "flat_h": 17,
                "exit_mode": "time_stop",
                "session_clock": "Europe/London",
                "local_range": "08:00-09:00 London",
            },
            "protocol": (
                "fixes/rerun_dev.py run_fx: continuous run from 300 M15 bars before the OOS "
                "start 2021-12-10, metrics on bars >= 2021-12-10 through 2024-12-31."
            ),
            "risk": (
                "apexbt RiskConfig defaults plus rolling 20-day 6% drawdown breaker "
                "(rolling_dd_breaker_enabled=True, windows=((20, 0.06),), halt entries only)"
            ),
            "code": _code_ref(
                "research/gate3b/fixes/fx-majors/strategies.py",
                "research/gate3b/fixes/rerun_dev.py",
                "research/gate3b/fx-majors/code/data_loader.py",
            ),
        },
        n_boot=n_boot,
        block_len=block_len,
        seed=seed,
    )

    configs["P3_USDJPY_ORBASIA_M15_STD"] = _config_entry(
        series=gen_usdjpy_asian(),
        meta={
            "priority": "P3",
            "symbol": "USDJPY",
            "timeframe": "M15",
            "profile_id": "exness-standard",
            "strategy_id": "ORBASIA_0_6_time_stop",
            "strategy_version": (
                "DST-fixed copy (identical to the original for the Asian range, which is on UTC)"
            ),
            "params": {
                "session_name": "ORB_ASIAN",
                "range_start_h": 0,
                "range_end_h": 6,
                "entry_end_h": 11,
                "flat_h": 17,
                "exit_mode": "time_stop",
                "session_clock": "UTC",
            },
            "protocol": (
                "fixes/rerun_dev.py run_fx: continuous run from 300 M15 bars before the OOS "
                "start 2021-12-10, metrics on bars >= 2021-12-10 through 2024-12-31."
            ),
            "risk": "apexbt RiskConfig defaults (1% risk/trade, owner limits), breaker off",
            "code": _code_ref(
                "research/gate3b/fixes/fx-majors/strategies.py",
                "research/gate3b/fixes/rerun_dev.py",
                "research/gate3b/fx-majors/code/data_loader.py",
            ),
        },
        n_boot=n_boot,
        block_len=block_len,
        seed=seed,
    )

    port_series, _sim = gen_portfolio(3.0)
    configs["PORTFOLIO_EQW_M6"] = _config_entry(
        series=port_series,
        meta={
            "priority": "PORTFOLIO",
            "symbol": "PORTFOLIO",
            "timeframe": "H4",
            "profile_id": "mixed: cent slots + NZDJPY on exness-standard (USD)",
            "strategy_id": "M6_EQUAL_WEIGHT",
            "members": {
                "BTC_T09_H4": {
                    "profile": "exness-standard-cent",
                    "params": {
                        "channels": [20, 40, 80, 160],
                        "stop_atr_mult": 3.0,
                        "mode": "long_short",
                    },
                    "note": (
                        "stop 3.0 = the live shadow registry config T09_BTC_H4_CENT; the Gate "
                        "3C component used the BTC replica with stop 2.0 (see sensitivity)."
                    ),
                },
                "XAU_T09_H4": {
                    "profile": "exness-standard-cent",
                    "params": {
                        "channels": [[20, 10]],
                        "exit_mode": "atr_trail",
                        "stop_atr_mult": 2.0,
                    },
                },
                "NZDJPY_SQZ_H4": {
                    "profile": "exness-standard",
                    "params": {
                        "pct_win": 60,
                        "bo_n": 10,
                        "exit_mode": "fixed_2p5r",
                        "stop_atr_mult": 1.5,
                    },
                    "note": "Standard profile; PnL in USD via USDJPY conversion.",
                },
                "BTC_ROC_EXITS_H4": {
                    "profile": "exness-standard-cent",
                    "params": {
                        "roc_d": 20,
                        "exit_mode": "trail",
                        "trail_k": 2.5,
                        "stop_atr_mult": 2.0,
                        "mode": "long_short",
                    },
                },
            },
            "protocol": (
                "gate3c/selection stage1 component generation (continuous standalone runs at "
                "1% risk, BTC financing 15%) + stage2 M6 equal-weight portfolio simulation: "
                "quarterly equal weights, 0.5% slot risk per trade, owner limits (1% max per "
                "trade, 4 concurrent positions, 2% aggregate open risk, 2.5% daily halt), "
                "rolling 5d 4% / 20d 6% breaker halting new entries. Dev 2019-01-01 to "
                "2024-12-31; only component dates <= 2024-12-31 are used."
            ),
            "risk": (
                "0.5% slot risk; owner limits; rolling 5d 4% / 20d 6% breaker on "
                "(proposed defaults pending owner approval)"
            ),
            "code": _code_ref(
                "research/gate3c/selection/stage1_generate_components.py",
                "research/gate3c/selection/stage2_selection_engine.py",
                "research/gate3b/btc/strategies_btc.py",
                "research/gate3b/fixes/metals/strategies.py",
                "research/gate3b/fx-crosses/strategies.py",
            ),
        },
        n_boot=n_boot,
        block_len=block_len,
        seed=seed,
    )

    sens_series, _ = gen_portfolio(2.0)
    sens = _config_entry(
        series=sens_series,
        meta={"btc_t09_stop_atr_mult": 2.0},
        n_boot=n_boot,
        block_len=block_len,
        seed=seed,
    )

    for c in configs.values():
        c["harness_git_sha"] = harness_sha

    return {
        "schema_version": "1.0",
        "generated_at_utc": datetime.now(UTC).isoformat(),
        "initial_equity_usd": 500.0,
        "development_cutoff": "2024-12-31T23:59:59Z",
        "holdout_used": False,
        "bootstrap": {
            "method": "moving_block_bootstrap",
            "block_len_days": block_len,
            "n_boot": n_boot,
            "seed": seed,
            "seed_policy": "numpy default_rng(seed) re-seeded for each config",
            "day_basis": "UTC calendar days (weekends included as flat days for FX/metals)",
            "trade_counting": "closed trades counted on their exit day",
        },
        "generator": {
            "script": "research/live/scripts/build_shadow_forecasts.py",
            "reference_method": "research/live/scripts/build_forecasts.py (T09 BTC)",
        },
        "configs": configs,
        "sensitivity_not_registered": {
            "PORTFOLIO_EQW_M6_BTC_T09_STOP2": {
                "note": (
                    "Same portfolio but BTC T09 H4 with stop_atr_mult 2.0, the Gate 3C "
                    "selection-study component. Informational only; not a registered band."
                ),
                "oos_summary": sens["oos_summary"],
                "horizons": sens["horizons"],
            }
        },
        "disable_conditions": DISABLE_CONDITIONS,
    }


def _fmt_params(c: dict[str, Any]) -> str:
    if "members" in c:
        return "; ".join(
            f"{k} ({v['profile']}): {json.dumps(v['params'])}" for k, v in c["members"].items()
        )
    return json.dumps(c["params"])


def render_markdown(payload: dict[str, Any]) -> str:
    bt = payload["bootstrap"]
    lines = [
        "# Pre-Registered Live Shadow Forecast Bands: P1-P3 Candidates and Equal-Weight Portfolio",
        "",
        f"- **Generated (UTC):** `{payload['generated_at_utc']}`",
        f"- **Development cutoff:** `{payload['development_cutoff']}` (holdout 2025-2026 not used)",
        (
            f"- **Method:** Moving block bootstrap (`block_len={bt['block_len_days']}d`, "
            f"`n_boot={bt['n_boot']}`, `seed={bt['seed']}`, re-seeded per config), identical to "
            "the T09 BTC bands in `T09_btc_cent_forecast.md`"
        ),
        f"- **Virtual equity:** `${payload['initial_equity_usd']:.2f}` per standalone candidate",
        "",
        (
            "These bands are committed to Git **before** these candidates start shadow trading. "
            "The commit SHA of this file is the forecast SHA recorded in the shadow ledger "
            "headers, so live results are judged strictly against pre-registered expectations."
        ),
        "",
        "## Reproduction of reported development OOS results",
        "",
        "| Config | Reported dev OOS Sharpe | Reproduced | Reported trades | Reproduced | Source |",
        "|---|---:|---:|---:|---:|---|",
    ]
    for cid, c in payload["configs"].items():
        o = c["oos_summary"]
        if "reported_dev_oos_sharpe" in o:
            lines.append(
                f"| {cid} | {o['reported_dev_oos_sharpe']:.4f} | "
                f"{o['reproduced_dev_oos_sharpe']:.4f} | {o['reported_trades']} | "
                f"{o['reproduced_trades']} | {o['reported_source']} |"
            )
        else:
            lines.append(
                f"| {cid} | n/a (new 4-slot subset) | {o['dev_oos_sharpe']:.4f} | n/a | "
                f"{o['dev_oos_trades_by_entry']} | Gate 3C M6 method, this subset not published |"
            )
    lines.append("")

    for cid, c in payload["configs"].items():
        o = c["oos_summary"]
        w = c["oos_window"]
        lines.extend(
            [
                f"## {cid} ({c['priority']})",
                "",
                f"- **Instrument / timeframe / profile:** {c['symbol']} {c['timeframe']} "
                f"`{c['profile_id']}`",
                f"- **Strategy:** `{c['strategy_id']}`",
                f"- **Params:** {_fmt_params(c)}",
                f"- **Protocol:** {c['protocol']}",
                f"- **Risk:** {c['risk']}",
                "- **Code:** "
                + ", ".join(f"`{r['path']}` @ `{r['git_sha'][:12]}`" for r in c["code"])
                + f", harness `research/gate3/harness/src` @ `{c['harness_git_sha'][:12]}`",
                (
                    f"- **Calibration window:** {w['start'][:10]} to {w['end'][:10]} "
                    f"({w['calendar_days']} calendar days)"
                ),
                (
                    f"- **Dev OOS baseline:** daily-equity return "
                    f"`{o['daily_total_return_pct']:.2f}%`, max DD `{o['daily_max_dd_pct']:.2f}%`, "
                    f"closed trades `{o['trades_counted_on_exit_day']}`, win rate "
                    f"`{o['win_rate_pct']:.1f}%`"
                ),
                "",
                "| Horizon | Metric | p05 | p25 | p50 (Median) | p75 | p95 | Mean | Std |",
                "|---|---|---:|---:|---:|---:|---:|---:|---:|",
            ]
        )
        for h_key in ("30d", "60d", "90d"):
            for metric_name, label in (
                ("return_pct", "Return (%)"),
                ("max_dd_pct", "Max DD (%)"),
                ("trade_count", "Trades"),
                ("win_rate_pct", "Win Rate (%)"),
            ):
                q = c["horizons"][h_key][metric_name]
                lines.append(
                    f"| {h_key} | {label} | {q['p05']:.2f} | {q['p25']:.2f} | "
                    f"{q['p50']:.2f} | {q['p75']:.2f} | {q['p95']:.2f} | "
                    f"{q['mean']:.2f} | {q['std']:.2f} |"
                )
        lines.append("")

    sens = payload["sensitivity_not_registered"]["PORTFOLIO_EQW_M6_BTC_T09_STOP2"]
    so = sens["oos_summary"]
    lines.extend(
        [
            "## Sensitivity (not registered): portfolio with BTC T09 H4 stop 2.0",
            "",
            sens["note"],
            "",
            (
                f"Dev OOS Sharpe `{so['dev_oos_sharpe']:.4f}`, return "
                f"`{so['daily_total_return_pct']:.2f}%`, max DD `{so['daily_max_dd_pct']:.2f}%`."
            ),
            "",
            "| Horizon | Metric | p05 | p50 | p95 |",
            "|---|---|---:|---:|---:|",
        ]
    )
    for h_key in ("30d", "60d", "90d"):
        for metric_name, label in (
            ("return_pct", "Return (%)"),
            ("max_dd_pct", "Max DD (%)"),
            ("trade_count", "Trades"),
        ):
            q = sens["horizons"][h_key][metric_name]
            lines.append(
                f"| {h_key} | {label} | {q['p05']:.2f} | {q['p50']:.2f} | {q['p95']:.2f} |"
            )
    lines.append("")

    dc = payload["disable_conditions"]
    lines.extend(
        ["## Alarm and Disable Conditions (pre-registered)", "", dc["horizon_selection"], ""]
    )
    lines.append("| Code | Severity | Condition | Action |")
    lines.append("|---|---|---|---|")
    for r in dc["rules"]:
        lines.append(f"| {r['code']} | {r['severity']} | {r['condition']} | {r['action']} |")
    lines.extend(
        [
            "",
            (
                "Notes: standalone candidates are calibrated at the backtest default of 1% risk "
                "per trade. If a candidate is shadowed at a different slot risk (for example "
                "0.5% inside the portfolio), its return and drawdown bands scale linearly with "
                "the risk fraction to first order, but trade counts do not. Bands are "
                "calendar-day horizons. Low-frequency strategies can have wide win-rate bands."
            ),
            "",
        ]
    )
    return "\n".join(lines)


def main() -> None:
    ap = argparse.ArgumentParser(description="Build pre-registered P1-P3 shadow forecast bands.")
    ap.add_argument("--out-dir", type=Path, default=DEFAULT_OUT_DIR)
    ap.add_argument("--n-boot", type=int, default=N_BOOT)
    ap.add_argument("--block-len", type=int, default=BLOCK_LEN)
    ap.add_argument("--seed", type=int, default=SEED)
    args = ap.parse_args()
    payload = build(args.n_boot, args.block_len, args.seed)
    args.out_dir.mkdir(parents=True, exist_ok=True)
    json_path = args.out_dir / f"{OUT_STEM}.json"
    md_path = args.out_dir / f"{OUT_STEM}.md"
    json_path.write_text(json.dumps(payload, indent=2, default=str) + "\n", encoding="utf-8")
    md_path.write_text(render_markdown(payload) + "\n", encoding="utf-8")
    for cid, c in payload["configs"].items():
        h = c["horizons"]["30d"]
        print(
            f"[FORECAST] {cid}: 30d ret p05..p95 [{h['return_pct']['p05']:.2f}, "
            f"{h['return_pct']['p95']:.2f}] dd p95 {h['max_dd_pct']['p95']:.2f} "
            f"trades [{h['trade_count']['p05']:.0f}, {h['trade_count']['p95']:.0f}]"
        )
    print(f"Wrote {json_path} and {md_path}")


if __name__ == "__main__":
    main()
