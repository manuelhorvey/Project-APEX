"""Cross-check live-shadow candidates: same fixed config on Exness MT5 history vs HistData/Binance.

Continuous fixed-config runs through apexbt.BacktestEngine using the live shadow registry's
strategy builders, broker profiles, swaps and risk settings (research/live/src/apexlive/registry.py).
Primary runs use modelled profile spreads on both sources (spread column = NaN); a sensitivity run
uses the Exness recorded per-bar spread (zeros treated as missing -> modelled).
Offline research only.
"""

from __future__ import annotations

import os

import json
import math
import sys
from dataclasses import replace
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]  # repository root
from typing import Any

import numpy as np
import pandas as pd
from apexbt.engine import BacktestEngine

from apexlive.registry import (
    build_config_backtest_config,
    build_shadow_candidates_registry,
    load_profile_for_spec,
)

G = (
    Path(os.environ.get("APEX_DATA_ROOT", REPO / "research" / "gate3" / "data"))
    / "parquet"
)
E = (
    Path(
        os.environ.get(
            "APEX_EXNESS_DATA", REPO.parent / "apex-research" / "exness-data"
        )
    )
    / "parquet"
)
OUT = Path(__file__).resolve().parent
HOLDOUT = pd.Timestamp("2025-01-01", tz="UTC")
DEV_END = pd.Timestamp("2024-12-31 23:59:59", tz="UTC")

CANDS = {
    "P1_NZDJPY_SQZ_H4_STD": dict(sym="NZDJPY", tf="H4", aux="USDJPY", warm=400),
    "P1_XAUUSD_T09_H4_CENT": dict(sym="XAUUSD", tf="H4", aux=None, warm=400),
    "P2_BTCUSD_ROC_H4_CENT": dict(sym="BTCUSD", tf="H4", aux=None, warm=650),
    "P3_BTCUSD_VOLEXP_H4_CENT": dict(sym="BTCUSD", tf="H4", aux=None, warm=400),
    "P3_USDJPY_ORBLON_M15_CENT_DSTFIX_BRK20": dict(
        sym="USDJPY", tf="M15", aux=None, warm=700
    ),
    "P3_USDJPY_ORBASIA_M15_STD": dict(sym="USDJPY", tf="M15", aux=None, warm=700),
    "T09_BTC_D1_CENT": dict(sym="BTCUSD", tf="D1", aux=None, warm=130),
    "T09_BTC_H4_CENT": dict(sym="BTCUSD", tf="H4", aux=None, warm=350),
    "T09_BTC_H1_CENT": dict(sym="BTCUSD", tf="H1", aux=None, warm=420),
}
STEP_H = {"D1": 24, "H4": 4, "H1": 1, "M15": 0.25}


def ref_path(sym: str, tf: str) -> Path:
    src = "binance/BTCUSD" if sym == "BTCUSD" else f"histdata/{sym}"
    return G / src / f"{sym}_{tf}.parquet"


def load(path: Path, use_recorded_spread: bool = False) -> pd.DataFrame:
    df = pd.read_parquet(path).copy()
    df["ts"] = pd.to_datetime(df["ts"], utc=True).astype("datetime64[ns, UTC]")
    if "volume" not in df:
        df["volume"] = df["n_m1"].astype(float) if "n_m1" in df else 0.0
    if use_recorded_spread and "spread" in df:
        sp = df["spread"].astype(float)
        df["spread"] = sp.where(sp > 0, np.nan)
    else:
        df["spread"] = np.nan
    df = df.sort_values("ts").drop_duplicates("ts").reset_index(drop=True)
    return df[["ts", "open", "high", "low", "close", "volume", "spread"]]


def first_true_tf(df: pd.DataFrame, tf: str) -> pd.Timestamp:
    if tf == "D1":
        return df["ts"].iloc[0]
    step = df["ts"].diff().dt.total_seconds() / 3600
    ok = step <= STEP_H[tf] * 1.01
    # first index after which the modal step stays at tf: use first intraday step
    idx = np.flatnonzero(ok.to_numpy())
    return df["ts"].iloc[int(idx[0]) - 1] if len(idx) else df["ts"].iloc[-1]


def daily_metrics(
    eq: pd.DataFrame,
    trades: list[Any],
    t0: pd.Timestamp,
    t1: pd.Timestamp,
    bpy_days: float,
) -> dict[str, Any]:
    w = eq[(eq.ts >= t0) & (eq.ts <= t1)]
    if len(w) < 3:
        return dict(sharpe=None, total_return_pct=None, max_dd_pct=None, trades=0)
    base = float(w.equity.iloc[0])
    vals = w.equity.to_numpy() / base
    d = w.set_index("ts").equity.resample("1D").last().dropna()
    r = d.pct_change().dropna()
    sd = float(r.std(ddof=1)) if len(r) > 2 else 0.0
    sharpe = float(r.mean() / sd * math.sqrt(bpy_days)) if sd > 1e-12 else 0.0
    peak = np.maximum.accumulate(vals)
    dd = float(np.min(vals / peak - 1.0))
    tr = [t for t in trades if t0 <= pd.Timestamp(t.entry_ts) <= t1]
    return dict(
        sharpe=round(sharpe, 4),
        total_return_pct=round(float(vals[-1] - 1.0) * 100, 3),
        max_dd_pct=round(dd * 100, 3),
        trades=len(tr),
        start=str(w.ts.iloc[0]),
        end=str(w.ts.iloc[-1]),
    )


def run(
    spec: Any, data: dict[str, pd.DataFrame], sym: str, stress: float = 1.0
) -> tuple[pd.DataFrame, list[Any]]:
    cfg = build_config_backtest_config(spec)
    if stress != 1.0:
        cfg = replace(cfg, costs=replace(cfg.costs, spread_stress_mult=stress))
    res = BacktestEngine(profile=load_profile_for_spec(spec), config=cfg).run(
        data, spec.builder(), run_id="xcheck"
    )
    primary = set(data[sym]["ts"])
    eq = pd.DataFrame(
        [(pd.Timestamp(p.ts), float(p.equity_usd)) for p in res.equity_curve],
        columns=["ts", "equity"],
    )
    eq["ts"] = pd.to_datetime(eq.ts, utc=True)
    eq = eq[eq.ts.isin(primary)].reset_index(drop=True)
    return eq, list(res.trades)


def side_val(t: Any) -> int:
    s = str(t.side).lower()
    return 1 if "buy" in s or "long" in s else -1


def agreement(
    tr_a: list[Any],
    tr_b: list[Any],
    eq_a: pd.DataFrame,
    eq_b: pd.DataFrame,
    t0: pd.Timestamp,
    t1: pd.Timestamp,
) -> dict[str, Any]:
    a = {
        (pd.Timestamp(t.entry_ts), side_val(t))
        for t in tr_a
        if t0 <= pd.Timestamp(t.entry_ts) <= t1
    }
    b = {
        (pd.Timestamp(t.entry_ts), side_val(t))
        for t in tr_b
        if t0 <= pd.Timestamp(t.entry_ts) <= t1
    }
    inter, union = len(a & b), len(a | b)

    # position-state agreement: sign of exposure reconstructed from trades, sampled on common bars
    def state(tr: list[Any], ts: pd.DatetimeIndex) -> np.ndarray:
        st = np.zeros(len(ts))
        for t in tr:
            e, x = pd.Timestamp(t.entry_ts), pd.Timestamp(t.exit_ts)
            m = (ts >= e) & (ts < x)
            st[m] = side_val(t)
        return st

    common = pd.DatetimeIndex(
        sorted(
            set(eq_a.ts[(eq_a.ts >= t0) & (eq_a.ts <= t1)])
            & set(eq_b.ts[(eq_b.ts >= t0) & (eq_b.ts <= t1)])
        )
    )
    sa, sb = state(tr_a, common), state(tr_b, common)
    pos_agree = float(np.mean(sa == sb)) if len(common) else None
    active = (sa != 0) | (sb != 0)
    pos_agree_active = (
        float(np.mean(sa[active] == sb[active])) if active.any() else None
    )
    return dict(
        entries_ref=len(a),
        entries_exness=len(b),
        entries_matched=inter,
        entry_agreement_pct=round(100 * inter / union, 1) if union else None,
        position_agreement_pct=round(100 * pos_agree, 1)
        if pos_agree is not None
        else None,
        position_agreement_when_either_in_market_pct=round(100 * pos_agree_active, 1)
        if pos_agree_active is not None
        else None,
    )


def price_diff(
    ref: pd.DataFrame, ex: pd.DataFrame, t0: pd.Timestamp, t1: pd.Timestamp
) -> dict[str, Any]:
    a = ref[(ref.ts >= t0) & (ref.ts <= t1)].set_index("ts")
    b = ex[(ex.ts >= t0) & (ex.ts <= t1)].set_index("ts")
    j = a[["open", "high", "low", "close"]].join(
        b[["open", "high", "low", "close"]], how="inner", lsuffix="_r", rsuffix="_e"
    )
    if len(j) < 3:
        return dict(common_bars=len(j))
    cd = (j.close_e / j.close_r - 1.0).abs()
    rr = np.log(j.close_r).diff()
    re = np.log(j.close_e).diff()
    rng_r = (j.high_r - j.low_r) / j.close_r
    rng_e = (j.high_e - j.low_e) / j.close_e
    return dict(
        common_bars=int(len(j)),
        ref_bars=int(len(a)),
        exness_bars=int(len(b)),
        median_abs_close_diff_bps=round(float(cd.median()) * 1e4, 2),
        p95_abs_close_diff_bps=round(float(cd.quantile(0.95)) * 1e4, 2),
        return_corr=round(float(rr.corr(re)), 5),
        median_range_ref_bps=round(float(rng_r.median()) * 1e4, 2),
        median_range_exness_bps=round(float(rng_e.median()) * 1e4, 2),
    )


def spread_stats(sym: str, tf: str, profile_default: float) -> dict[str, Any]:
    df = pd.read_parquet(E / sym / f"{sym}_{tf}.parquet")
    df["ts"] = pd.to_datetime(df.ts, utc=True)
    out: dict[str, Any] = {"modelled_default_spread": profile_default}
    by = {}
    for y, g in df.groupby(df.ts.dt.year):
        sp = g.spread.astype(float)
        nz = sp[sp > 0]
        by[int(y)] = dict(
            zero_pct=round(float((sp == 0).mean()) * 100, 1),
            median_nonzero=round(float(nz.median()), 5) if len(nz) else None,
            p90_nonzero=round(float(nz.quantile(0.9)), 5) if len(nz) else None,
        )
    out["by_year"] = by
    sp = df.spread.astype(float)
    nz = sp[sp > 0]
    out["overall_median_nonzero"] = round(float(nz.median()), 5) if len(nz) else None
    out["overall_zero_pct"] = round(float((sp == 0).mean()) * 100, 1)
    if len(nz):
        out["exness_median_over_modelled"] = round(
            float(nz.median()) / profile_default, 3
        )
    return out


DEFAULT_SPREAD = {
    "NZDJPY": 0.022,
    "XAUUSD": 0.25,
    "BTCUSD": 25.0,
    "USDJPY": 0.012,
    "WTI": 0.04,
    "BRENT": 0.04,
}


def main() -> None:
    reg = build_shadow_candidates_registry()
    results: dict[str, Any] = {}
    for cid, c in CANDS.items():
        spec = reg.get(cid)
        sym, tf, aux = c["sym"], c["tf"], c["aux"]
        ex = load(E / sym / f"{sym}_{tf}.parquet")
        rf = load(ref_path(sym, tf))
        true_start = first_true_tf(ex, tf)
        ex_start = max(ex.ts.iloc[0], true_start)
        # restrict both to common span
        common_end = min(ex.ts.iloc[-1], rf.ts.iloc[-1])
        ex = ex[(ex.ts >= ex_start) & (ex.ts <= common_end)].reset_index(drop=True)
        rf = rf[(rf.ts >= ex_start) & (rf.ts <= common_end)].reset_index(drop=True)
        # evaluation start: after warmup bars on the Exness series
        warm_ts = ex.ts.iloc[min(c["warm"], len(ex) - 1)]
        dev0 = max(pd.Timestamp(warm_ts), ex_start)
        windows = {
            "dev": (dev0, DEV_END),
            "holdout_2025_latest_already_viewed": (HOLDOUT, common_end),
        }
        runs = {}
        for label, df in (("reference", rf), ("exness", ex)):
            data = {sym: df}
            if aux:
                ax = (
                    load(E / aux / f"{aux}_{tf}.parquet")
                    if label == "exness"
                    else load(ref_path(aux, tf))
                )
                ax = ax[(ax.ts >= ex_start) & (ax.ts <= common_end)].reset_index(
                    drop=True
                )
                data[aux] = ax
            runs[label] = run(spec, data, sym)
        # sensitivity: Exness recorded spreads (zeros -> modelled)
        ex_sp = load(E / sym / f"{sym}_{tf}.parquet", use_recorded_spread=True)
        ex_sp = ex_sp[(ex_sp.ts >= ex_start) & (ex_sp.ts <= common_end)].reset_index(
            drop=True
        )
        data = {sym: ex_sp}
        if aux:
            ax = load(E / aux / f"{aux}_{tf}.parquet")
            data[aux] = ax[(ax.ts >= ex_start) & (ax.ts <= common_end)].reset_index(
                drop=True
            )
        runs["exness_recorded_spread"] = run(spec, data, sym)

        entry: dict[str, Any] = dict(
            symbol=sym,
            timeframe=tf,
            profile=spec.profile_id,
            reference_source="Binance BTCUSDT" if sym == "BTCUSD" else "HistData",
            exness_true_tf_start=str(true_start),
            run_start=str(ex_start),
            eval_dev_start=str(dev0),
            common_end=str(common_end),
            windows={},
        )
        bpy = 365.0 if sym == "BTCUSD" else 252.0
        for wname, (t0, t1) in windows.items():
            w: dict[str, Any] = {}
            for label, (eq, tr) in runs.items():
                w[label] = daily_metrics(eq, tr, t0, t1, bpy)
            w["agreement"] = agreement(
                runs["reference"][1],
                runs["exness"][1],
                runs["reference"][0],
                runs["exness"][0],
                t0,
                t1,
            )
            w["price_diff"] = price_diff(rf, ex, t0, t1)
            entry["windows"][wname] = w
        entry["spread"] = spread_stats(sym, tf, DEFAULT_SPREAD[sym])
        entry["sharpe_basis"] = f"daily equity returns, annualised sqrt({int(bpy)})"
        results[cid] = entry
        print(
            cid,
            json.dumps(
                {
                    k: {
                        kk: (
                            vv.get("sharpe"),
                            vv.get("total_return_pct"),
                            vv.get("trades"),
                        )
                        for kk, vv in v.items()
                        if isinstance(vv, dict) and "sharpe" in vv
                    }
                    for k, v in entry["windows"].items()
                }
            ),
            flush=True,
        )
    (OUT / "crosscheck_results.json").write_text(
        json.dumps(results, indent=2, default=str) + "\n"
    )


if __name__ == "__main__":
    sys.exit(main())
