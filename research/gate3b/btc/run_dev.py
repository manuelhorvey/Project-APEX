"""Gate 3B BTCUSD development walk-forward runner (dev period only; holdout locked)."""

from __future__ import annotations

import json
import sys
import time
from collections import Counter
from multiprocessing import Pool
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

from apexbt import (
    BacktestConfig,
    BacktestEngine,
    CostConfig,
    ResearchOverrides,
    SwapRateConfig,
    TrialsLedger,
    ValidationConfig,
    load_profile,
    load_universe,
    run_walk_forward,
)
from apexbt.data import default_profiles_dir
import strategies_btc as S

OUT = HERE / "results"
OUT.mkdir(exist_ok=True)
BPY = {"D1": 365.0, "H4": 2190.0, "H1": 8760.0, "M15": 35040.0}
WF = {
    "D1": (730, 365, 130),
    "H4": (4380, 2190, 350),
    "H1": (17520, 8760, 400),
    "M15": (70080, 35040, 1600),
}
T09_CH = {
    "D1": [(10, 20, 40, 80), (20, 40, 80, 120)],
    "H4": [(20, 40, 80, 160), (40, 80, 160, 320)],
    "H1": [(24, 48, 96, 192), (48, 96, 192, 384)],
    "M15": [(96, 192, 384, 768), (192, 384, 768, 1536)],
}
T01 = {"D1": (252, 21), "H4": (1512, 126), "H1": (240, 24), "M15": (960, 96)}
PROFILES = {"cent": "exness-standard-cent.json", "std": "exness-standard.json"}
BASE_SWAP = 0.15
HOLDOUT = pd.Timestamp("2025-01-01", tz="UTC")


def swap_cfg(rate: float) -> CostConfig:
    return CostConfig(
        swaps={
            "BTCUSD": SwapRateConfig(
                mode="rate_diff",
                base_rate_annual=0.0,
                quote_rate_annual=0.0,
                broker_markup_annual=rate,
            )
        }
    )


def bt_cfg(tf: str, swap: float = BASE_SWAP, stress: float = 1.0) -> BacktestConfig:
    c = swap_cfg(swap)
    c = CostConfig(swaps=c.swaps, spread_stress_mult=stress)
    return BacktestConfig(timeframe=tf, bars_per_year=BPY[tf], costs=c)


def profile(key: str):
    return load_profile(
        default_profiles_dir() / PROFILES[key],
        overrides=ResearchOverrides(volume_step_fallback=0.01),
    )


def grids(tf: str) -> dict[str, list[dict[str, Any]]]:
    bpd = S.BPD[tf]
    ls = ["long_short", "long_only"]
    g: dict[str, list[dict[str, Any]]] = {}
    g["T09"] = [
        dict(channels=ch, stop_atr_mult=s, mode=m)
        for ch in T09_CH[tf]
        for s in (2.0, 3.0)
        for m in ls
    ]
    lb, rb = T01[tf]
    g["T01"] = [
        dict(lookback_bars=lb, rebalance_every_bars=rb, stop_atr_mult=s)
        for s in (1.5, 2.5)
    ]
    g["T02"] = [dict(stop_atr_mult=s, mode=m) for s in (1.5, 2.5) for m in ls]
    g["MA_CROSS"] = [
        dict(fast_d=f, slow_d=sl, stop_atr_mult=s, mode=m)
        for f, sl in ((10, 50), (20, 100))
        for s in (2.0, 3.0)
        for m in ls
    ]
    g["ROC_TREND"] = [
        dict(roc_d=n, stop_atr_mult=s, mode=m)
        for n in (20, 60)
        for s in (2.0, 3.0)
        for m in ls
    ]
    g["VOL_EXP"] = [
        dict(k=k, stop_atr_mult=s, mode=m)
        for k in (1.0, 1.2)
        for s in (2.0, 3.0)
        for m in ls
    ]
    g["WEEKEND"] = [
        dict(weekend_dir=1, stop_atr_mult=3.0),
        dict(weekend_dir=-1, stop_atr_mult=3.0),
    ]
    if tf in ("H1", "M15"):
        g["SESSION_BO"] = [dict(stop_atr_mult=1.5, mode=m) for m in ls]
    g["R09"] = [dict(z_entry=z, stop_atr_mult=2.0) for z in (2.0, 2.5)]
    g["BOLL"] = [dict(z_entry=2.0, stop_atr_mult=2.0, boll=True)]
    ch0 = T09_CH[tf][0]
    g["C1_T09_SMA"] = [
        dict(channels=ch0, stop_atr_mult=s, mode=m, gate="sma_trend")
        for s in (2.0, 3.0)
        for m in ls
    ]
    g["C2_T09_VOLEXP"] = [
        dict(channels=ch0, stop_atr_mult=s, mode=m, gate="vol_expansion")
        for s in (2.0, 3.0)
        for m in ls
    ]
    g["C3_VOTE"] = [
        dict(channels=ch0, stop_atr_mult=s, mode=m) for s in (2.0, 3.0) for m in ls
    ]
    # exit variants on the first parameter set of families 1, 4, 5, 6 (long_short & long_only)
    exits = [
        dict(exit_mode="target"),
        dict(exit_mode="trail", trail_k=2.5),
        dict(exit_mode="trail", trail_k=3.5),
        dict(exit_mode="time", time_bars=10 * bpd),
        dict(exit_mode="time", time_bars=20 * bpd),
        dict(exit_mode="channel", exit_ch=10 * bpd),
    ]
    for m in ls:
        g["T09_EXITS"] = g.get("T09_EXITS", []) + [
            dict(channels=ch0, stop_atr_mult=2.0, mode=m, **e) for e in exits
        ]
        g["MA_EXITS"] = g.get("MA_EXITS", []) + [
            dict(fast_d=20, slow_d=100, stop_atr_mult=2.0, mode=m, **e) for e in exits
        ]
        g["ROC_EXITS"] = g.get("ROC_EXITS", []) + [
            dict(roc_d=20, stop_atr_mult=2.0, mode=m, **e) for e in exits
        ]
        g["VOLEXP_EXITS"] = g.get("VOLEXP_EXITS", []) + [
            dict(k=1.0, stop_atr_mult=2.0, mode=m, **e) for e in exits
        ]
    return g


def build(fam: str, tf: str, swap_t09_emit: bool = True):
    base = fam.replace("_EXITS", "")

    def b(p: dict[str, Any]):
        p = dict(p)
        if "channels" in p:
            p["channels"] = tuple(p["channels"])
        if base in ("T09", "C1_T09_SMA", "C2_T09_VOLEXP"):
            s = S.T09Replica(tf, **p)
        elif base == "C3_VOTE":
            s = S.VoteCombo(tf, **p)
        elif base == "T01":
            s = S.TSMOM(tf, **p)
        elif base == "T02":
            s = S.TrendBlend(tf, **p)
        elif base == "MA_CROSS" or base == "MA":
            s = S.MACross(tf, **p)
        elif base == "ROC_TREND" or base == "ROC":
            s = S.ROCTrend(tf, **p)
        elif base == "VOL_EXP" or base == "VOLEXP":
            s = S.VolExpansionBreakout(tf, **p)
        elif base == "WEEKEND":
            s = S.Weekend(tf, **p)
        elif base == "SESSION_BO":
            s = S.SessionBreakout(tf, **p)
        elif base in ("R09", "BOLL"):
            s = S.ZReversion(tf, **p)
        else:
            raise ValueError(fam)
        s.name = fam
        return s

    return b


def daily_equity(points) -> pd.Series:
    if not points:
        return pd.Series(dtype=float)
    s = pd.Series(
        [p.equity_usd for p in points], index=pd.DatetimeIndex([p.ts for p in points])
    )
    return s


def stitch(curves: list[pd.Series]) -> pd.Series:
    """Chain fold equity curves into one compounded curve starting at 500."""
    out = []
    level = 500.0
    for c in curves:
        if len(c) == 0:
            continue
        r = c.pct_change().fillna(c.iloc[0] / 500.0 - 1.0)
        for t, x in r.items():
            level *= 1.0 + x
            out.append((t, level))
    return pd.Series([v for _, v in out], index=pd.DatetimeIndex([t for t, _ in out]))


def perf(eq: pd.Series) -> dict[str, float]:
    if len(eq) < 3:
        return {
            "sharpe": 0.0,
            "total_return": 0.0,
            "cagr": 0.0,
            "max_dd": 0.0,
            "n": len(eq),
        }
    d = eq.resample("1D").last().dropna()
    r = d.pct_change().dropna()
    sr = float(r.mean() / r.std(ddof=1) * np.sqrt(365)) if r.std(ddof=1) > 0 else 0.0
    dd = float((1 - d / d.cummax()).max())
    yrs = len(d) / 365.0
    tot = float(eq.iloc[-1] / 500.0 - 1)
    cagr = float((1 + tot) ** (1 / yrs) - 1) if tot > -1 and yrs > 0 else -1.0
    dn = r[r < 0]
    sortino = (
        float(r.mean() / np.sqrt(np.mean(dn**2)) * np.sqrt(365))
        if len(dn) and np.mean(dn**2) > 0
        else 0.0
    )
    return {
        "sharpe": sr,
        "sortino": sortino,
        "total_return": tot,
        "cagr": cagr,
        "max_dd": dd,
        "n_days": int(len(d)),
        "skew": float(r.skew()) if len(r) > 2 else 0.0,
        "kurt": float(r.kurt()) if len(r) > 3 else 0.0,
    }


def rolling_dd(eq: pd.Series, win: int) -> float:
    d = eq.resample("1D").last().dropna().values
    worst = 0.0
    for i in range(len(d)):
        seg = d[i : i + win + 1]
        if len(seg) < 2:
            break
        pk = np.maximum.accumulate(seg)
        worst = max(worst, float(np.max(1 - seg / pk)))
    return worst


def run_job(args):
    prof_key, tf, fam, swap = args
    t0 = time.time()
    tag0 = f"{prof_key}_{tf}_{fam}_swap{int(swap * 100)}"
    if (OUT / "dev" / f"{tag0}.json").exists():
        return tag0, "cached", None, 0.0
    data = load_universe(["BTCUSD"], tf)
    is_b, oos_b, warm = WF[tf]
    ledger = TrialsLedger(
        HERE / "ledgers" / f"dev_{prof_key}_{tf}_{fam}_swap{int(swap * 100)}.jsonl"
    )
    grid_list = grids(tf)[fam]
    # run_walk_forward wants dict-of-lists; emulate by encoding configs as index
    keys = sorted({k for g in grid_list for k in g})
    # configs may have heterogeneous keys (exit variants) -> use index grid
    pg = {"cfg_idx": list(range(len(grid_list)))}
    builder = build(fam, tf)
    rep = run_walk_forward(
        data=data,
        profile=profile(prof_key),
        bt_config=bt_cfg(tf, swap),
        val_config=ValidationConfig(
            holdout_start_utc="2025-01-01T00:00:00Z",
            wf_mode="rolling",
            is_bars=is_b,
            oos_bars=oos_b,
            step_bars=oos_b,
        ),
        strategy_builder=lambda p: builder(grid_list[p["cfg_idx"]]),
        param_grid=pg,
        ledger=ledger,
        warmup_bars=warm,
    )
    curves = [daily_equity(f.oos_result.equity_curve) for f in rep.folds]
    eq = stitch(curves)
    trades = [t for f in rep.folds for t in f.oos_result.trades]
    skips = Counter(s.reason.value for f in rep.folds for s in f.oos_result.skipped)
    pn = np.array([t.net_pnl_usd for t in trades])
    pf = float(pn[pn > 0].sum() / abs(pn[pn < 0].sum())) if (pn < 0).any() else 0.0
    res = {
        "profile": prof_key,
        "tf": tf,
        "family": fam,
        "swap": swap,
        "folds": [
            {
                "fold": f.fold_idx,
                "oos_start": f.oos_start,
                "oos_end": f.oos_end,
                "selected": grid_list[f.selected_params["cfg_idx"]],
                "is_sharpe": f.is_metric,
                "oos_sharpe_bar": f.oos_result.metrics.get("sharpe"),
                "oos_trades": f.oos_result.metrics.get("trade_count"),
            }
            for f in rep.folds
        ],
        "metrics": perf(eq),
        "trades": len(trades),
        "profit_factor": pf,
        "win_rate": float((pn > 0).mean()) if len(pn) else 0.0,
        "costs_usd": float(
            sum(t.spread_slippage_cost_usd + t.commission_usd for t in trades)
        ),
        "swaps_usd": float(sum(t.swap_usd for t in trades)),
        "skipped": dict(skips),
        "skipped_total": int(sum(skips.values())),
        "roll5_dd": rolling_dd(eq, 5) if len(eq) else 0.0,
        "roll20_dd": rolling_dd(eq, 20) if len(eq) else 0.0,
        "n_trials_logged": ledger.count(),
        "runtime_s": round(time.time() - t0, 1),
    }
    tag = f"{prof_key}_{tf}_{fam}_swap{int(swap * 100)}"
    (OUT / "dev").mkdir(exist_ok=True)
    (OUT / "dev" / f"{tag}.json").write_text(json.dumps(res, indent=1, default=str))
    pd.DataFrame({"equity": eq}).to_parquet(OUT / "dev" / f"{tag}_eq.parquet")
    return tag, res["metrics"].get("sharpe"), res["trades"], res["runtime_s"]


if __name__ == "__main__":
    (HERE / "ledgers").mkdir(exist_ok=True)
    tfs = sys.argv[1].split(",") if len(sys.argv) > 1 else ["D1", "H4", "H1", "M15"]
    swap = float(sys.argv[2]) if len(sys.argv) > 2 else BASE_SWAP
    jobs = []
    for tf in tfs:
        for fam in grids(tf):
            for pk in ("cent", "std"):
                jobs.append((pk, tf, fam, swap))
    # heavy jobs first
    order = {"D1": 0, "H4": 1, "H1": 2, "M15": 3}
    jobs.sort(key=lambda j: order[j[1]])
    jobs = [
        j
        for j in jobs
        if not (
            OUT / "dev" / f"{j[0]}_{j[1]}_{j[2]}_swap{int(j[3] * 100)}.json"
        ).exists()
    ]
    print("jobs to run:", len(jobs), flush=True)
    with Pool(2) as pool:
        for out in pool.imap_unordered(run_job, jobs):
            print(out, flush=True)
