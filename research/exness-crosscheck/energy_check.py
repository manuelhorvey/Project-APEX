"""WTI T09 and Brent seasonality re-check on Exness D1 vs the original HistData/Yahoo sources."""

from __future__ import annotations

import os
import json, sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]  # repository root
import numpy as np, pandas as pd

sys.path.insert(0, str(REPO / "research" / "gate3b" / "energy"))
import common as C  # noqa
from run_discovery import get_family_specs  # noqa
from run_evaluation import eval_single_run  # noqa
from apexbt.validation import run_walk_forward  # noqa

E = (
    Path(
        os.environ.get(
            "APEX_EXNESS_DATA", REPO.parent / "apex-research" / "exness-data"
        )
    )
    / "parquet"
)
OUT = Path(__file__).resolve().parent
PROF = "exness-standard-cent"


def clean(df):
    return C._clean_ohlc(df)


def exness(sym, drop_weekend=True):
    df = pd.read_parquet(E / sym / f"{sym}_D1.parquet")
    df["ts"] = pd.to_datetime(df.ts, utc=True)
    n0 = len(df)
    if drop_weekend:
        df = df[df.ts.dt.dayofweek < 5]
    df = clean(df)
    df["spread"] = np.nan
    return df, n0 - len(df)


def hist(sym):
    return C._clean_ohlc(
        pd.read_parquet(
            C.DATA_ROOT / "parquet" / "histdata" / sym / f"{sym}_D1.parquet"
        )
    )


def yahoo_wti():
    return C._clean_ohlc(
        pd.read_parquet(C.DATA_ROOT / "parquet" / "yahoo" / "WTI" / "WTI_D1.parquet")
    )


def builder_for(sym, fam, params):
    spec = next(s for s in get_family_specs(sym, "D1") if s["family"] == fam)
    return lambda: spec["builder"](params)


def wf_fixed(sym, df_dev, build, mult):
    prof = C.load_profiles()[PROF]
    wf = run_walk_forward(
        data={sym: df_dev},
        profile=prof,
        bt_config=C.build_bt_config(sym, "D1", mult),
        val_config=C.wf_config_for("D1", holdout_start=None),
        strategy_builder=lambda _p: build(),
        param_grid={"_": [0]},
        ledger=None,
    )
    m, rets, trades = C.stitch_oos_results(wf.folds, C.BARS_PER_YEAR["D1"])
    folds = [
        (
            str(f.oos_result.equity_curve[0].ts)[:10],
            str(f.oos_result.equity_curve[-1].ts)[:10],
        )
        for f in wf.folds
        if f.oos_result.equity_curve
    ]
    # daily equity of stitched curve for later use
    return m, trades, folds


def holdout(sym, df, build, mult, start="2025-01-01"):
    m, rets, trades, eq = eval_single_run(
        sym,
        PROF,
        "D1",
        df,
        build,
        active_from=pd.Timestamp(start, tz="UTC").to_pydatetime(),
        spread_stress_mult=mult,
    )
    return m, trades


def continuous(sym, df, build, mult, start, end=None):
    d = df if end is None else df[df.ts <= pd.Timestamp(end, tz="UTC")]
    m, rets, trades, eq = eval_single_run(
        sym,
        PROF,
        "D1",
        d.reset_index(drop=True),
        build,
        active_from=pd.Timestamp(start, tz="UTC").to_pydatetime(),
        spread_stress_mult=mult,
    )
    return m, trades


def small(m):
    return {
        k: m.get(k)
        for k in (
            "sharpe",
            "total_return",
            "max_drawdown",
            "trade_count",
            "win_rate",
            "profit_factor",
        )
    }


def tlist(trades):
    return [
        (
            str(pd.Timestamp(t.entry_ts))[:10],
            1 if "buy" in str(t.side).lower() or "long" in str(t.side).lower() else -1,
        )
        for t in trades
    ]


def agree(a, b, tol_days=3):
    A = tlist(a)
    B = tlist(b)
    used = set()
    hit = 0
    for d, s in A:
        best = None
        for j, (d2, s2) in enumerate(B):
            if j in used or s2 != s:
                continue
            dd = abs((pd.Timestamp(d) - pd.Timestamp(d2)).days)
            if dd <= tol_days and (best is None or dd < best[0]):
                best = (dd, j)
        if best:
            used.add(best[1])
            hit += 1
    union = len(A) + len(B) - hit
    return dict(
        ref_trades=len(A),
        exness_trades=len(B),
        matched_within_3d=hit,
        agreement_pct=round(100 * hit / union, 1) if union else None,
    )


def price_cmp(ref, ex, shift_ref_days, t0, t1):
    t0 = pd.Timestamp(t0, tz="UTC")
    t1 = pd.Timestamp(t1, tz="UTC")
    a = ref.copy()
    b = ex.copy()
    a["d"] = (a.ts + pd.Timedelta(days=shift_ref_days)).dt.normalize()
    b["d"] = b.ts.dt.normalize()
    a = a[(a.d >= t0) & (a.d <= t1)].drop_duplicates("d").set_index("d")
    b = b[(b.d >= t0) & (b.d <= t1)].drop_duplicates("d").set_index("d")
    j = a[["close"]].join(b[["close"]], how="inner", lsuffix="_r", rsuffix="_e")
    cd = (j.close_e / j.close_r - 1).abs()
    rr = np.log(j.close_r).diff()
    re = np.log(j.close_e).diff()
    return dict(
        common_days=int(len(j)),
        ref_days=int(len(a)),
        exness_days=int(len(b)),
        median_abs_close_diff_pct=round(float(cd.median()) * 100, 3),
        p95_abs_close_diff_pct=round(float(cd.quantile(0.95)) * 100, 3),
        daily_return_corr=round(float(rr.corr(re)), 4),
    )


def spread_info(sym):
    df = pd.read_parquet(E / sym / f"{sym}_D1.parquet")
    df["ts"] = pd.to_datetime(df.ts, utc=True)
    df = df[df.ts.dt.dayofweek < 5]
    out = {}
    for y, g in df.groupby(df.ts.dt.year):
        sp = g.spread.astype(float)
        nz = sp[sp > 0]
        out[int(y)] = dict(
            zero_pct=round(float((sp == 0).mean()) * 100, 1),
            median_nonzero=round(float(nz.median()), 4) if len(nz) else None,
            p90_nonzero=round(float(nz.quantile(0.9)), 4) if len(nz) else None,
        )
    return out


def recorded_spread_variant(sym):
    df = pd.read_parquet(E / sym / f"{sym}_D1.parquet")
    df["ts"] = pd.to_datetime(df.ts, utc=True)
    df = df[df.ts.dt.dayofweek < 5]
    df = clean(df)
    df["spread"] = df["spread"].where(df["spread"] > 0, np.nan)
    return df


res = {}
H = pd.Timestamp("2025-01-01", tz="UTC")

# ---------------- WTI T09 ----------------
wti_params = {"channels": [10, 20, 40, 60], "exit_mode": "fixed_2p5r"}
bw = builder_for("WTI", "T09_DONCHIAN", wti_params)
h = hist("WTI")
h_dev = h[h.ts < C.WTI_GAP_CUTOFF_TS].reset_index(drop=True)
y = yahoo_wti()
exw, dropped_w = exness("WTI")
exw_raw, _ = exness("WTI", drop_weekend=False)
exw_rec = recorded_spread_variant("WTI")
W = {}
W["weekend_bars_dropped_exness"] = dropped_w
for label, df in (
    ("histdata_dev", h_dev),
    (
        "exness_dev_same_cutoff",
        exw[exw.ts < C.WTI_GAP_CUTOFF_TS].reset_index(drop=True),
    ),
    ("exness_dev_full_to_2024", exw[exw.ts < H].reset_index(drop=True)),
    ("histdata_plus_exness_gapfill_note", None),
):
    if df is None:
        continue
    W[label] = {
        "rows": len(df),
        "start": str(df.ts.iloc[0])[:10],
        "end": str(df.ts.iloc[-1])[:10],
    }
    for mult in (1.0, 1.5, 2.0):
        m, tr, folds = wf_fixed("WTI", df, bw, mult)
        W[label][f"wf_fixed_{mult}x"] = small(m)
        if mult == 1.0:
            W[label]["folds"] = [folds[0], folds[-1], len(folds)] if folds else None
            W[label]["_trades"] = tr
# continuous fixed runs on identical windows
for label, df in (
    ("histdata", h),
    ("yahoo", y),
    ("exness", exw),
    ("exness_with_weekend_bars", exw_raw),
    ("exness_recorded_spread", exw_rec),
):
    W.setdefault("continuous", {})[label] = {}
    for wname, (a, b) in {
        "dev_2018-07_to_2023-11_histdata_coverage": ("2018-07-09", "2023-11-30"),
        "dev_2018-07_to_2024-12": ("2018-07-09", "2024-12-31"),
        "y2025_latest": ("2025-01-01", None),
    }.items():
        if label == "histdata" and wname != "dev_2018-07_to_2023-11_histdata_coverage":
            continue
        for mult in (1.0, 1.5):
            m, tr = continuous("WTI", df, bw, mult, a, b)
            W["continuous"][label][f"{wname}_{mult}x"] = small(m)
            if mult == 1.0:
                W["continuous"][label][f"{wname}_trades"] = tlist(tr)
# holdout protocol (warmup from 2023-06, active from 2025)
for label, df in (
    (
        "yahoo_CLF",
        y[y.ts >= pd.Timestamp("2023-06-01", tz="UTC")].reset_index(drop=True),
    ),
    (
        "exness",
        exw[exw.ts >= pd.Timestamp("2023-06-01", tz="UTC")].reset_index(drop=True),
    ),
    (
        "exness_recorded_spread",
        exw_rec[exw_rec.ts >= pd.Timestamp("2023-06-01", tz="UTC")].reset_index(
            drop=True
        ),
    ),
):
    W.setdefault("holdout_protocol", {})[label] = {}
    for mult in (1.0, 1.5):
        m, tr = holdout("WTI", df, bw, mult)
        W["holdout_protocol"][label][f"{mult}x"] = small(m)
        if mult == 1.0:
            W["holdout_protocol"][label]["trades"] = tlist(tr)
    W["holdout_protocol"][label]["end"] = str(df.ts.iloc[-1])[:10]
W["agreement_continuous_dev"] = agree(
    [
        type("T", (), {"entry_ts": d, "side": "buy" if s > 0 else "sell"})
        for d, s in W["continuous"]["histdata"][
            "dev_2018-07_to_2023-11_histdata_coverage_trades"
        ]
    ],
    [
        type("T", (), {"entry_ts": d, "side": "buy" if s > 0 else "sell"})
        for d, s in W["continuous"]["exness"][
            "dev_2018-07_to_2023-11_histdata_coverage_trades"
        ]
    ],
)
W["agreement_holdout_yahoo_vs_exness"] = agree(
    [
        type("T", (), {"entry_ts": d, "side": "buy" if s > 0 else "sell"})
        for d, s in W["holdout_protocol"]["yahoo_CLF"]["trades"]
    ],
    [
        type("T", (), {"entry_ts": d, "side": "buy" if s > 0 else "sell"})
        for d, s in W["holdout_protocol"]["exness"]["trades"]
    ],
)
W["price_histdata_vs_exness_dev"] = price_cmp(
    h, exw, 1, pd.Timestamp("2018-07-09"), pd.Timestamp("2023-11-30")
)
W["price_yahoo_vs_exness_2025"] = price_cmp(
    y, exw, 0, pd.Timestamp("2025-01-01"), pd.Timestamp("2026-12-31")
)
W["price_yahoo_vs_exness_dev"] = price_cmp(
    y, exw, 0, pd.Timestamp("2018-07-09"), pd.Timestamp("2024-12-31")
)
W["exness_spread_by_year"] = spread_info("WTI")
res["WTI_T09"] = W

# ---------------- BRENT seasonality ----------------
bp = {"exit_mode": "signal", "mode": "driving_seasonal"}
bb = builder_for("BRENT", "REOPENED_ENERGY_SEASONALITY", bp)
hb = hist("BRENT")
exb, dropped_b = exness("BRENT")
exb_rec = recorded_spread_variant("BRENT")
B = {"weekend_bars_dropped_exness": dropped_b}
for label, df in (
    ("histdata_dev", hb[hb.ts < H].reset_index(drop=True)),
    ("exness_dev", exb[exb.ts < H].reset_index(drop=True)),
):
    B[label] = {
        "rows": len(df),
        "start": str(df.ts.iloc[0])[:10],
        "end": str(df.ts.iloc[-1])[:10],
    }
    for mult in (1.0, 1.5, 2.0):
        m, tr, folds = wf_fixed("BRENT", df, bb, mult)
        B[label][f"wf_fixed_{mult}x"] = small(m)
        if mult == 1.0:
            B[label]["folds"] = [folds[0], folds[-1], len(folds)] if folds else None
for label, df in (
    ("histdata", hb),
    ("exness", exb),
    ("exness_recorded_spread", exb_rec),
):
    B.setdefault("continuous", {})[label] = {}
    for wname, (a, b) in {
        "dev_2020-01_to_2024-12": ("2020-01-14", "2024-12-31"),
        "y2025_latest": ("2025-01-01", None),
    }.items():
        for mult in (1.0, 1.5):
            m, tr = continuous("BRENT", df, bb, mult, a, b)
            B["continuous"][label][f"{wname}_{mult}x"] = small(m)
            if mult == 1.0:
                B["continuous"][label][f"{wname}_trades"] = tlist(tr)
for label, df in (
    (
        "histdata",
        hb[hb.ts >= pd.Timestamp("2023-06-01", tz="UTC")].reset_index(drop=True),
    ),
    (
        "exness",
        exb[exb.ts >= pd.Timestamp("2023-06-01", tz="UTC")].reset_index(drop=True),
    ),
):
    B.setdefault("holdout_protocol", {})[label] = {"end": str(df.ts.iloc[-1])[:10]}
    for mult in (1.0, 1.5):
        m, tr = holdout("BRENT", df, bb, mult)
        B["holdout_protocol"][label][f"{mult}x"] = small(m)
        if mult == 1.0:
            B["holdout_protocol"][label]["trades"] = tlist(tr)
B["agreement_continuous_dev"] = agree(
    [
        type("T", (), {"entry_ts": d, "side": "buy" if s > 0 else "sell"})
        for d, s in B["continuous"]["histdata"]["dev_2020-01_to_2024-12_trades"]
    ],
    [
        type("T", (), {"entry_ts": d, "side": "buy" if s > 0 else "sell"})
        for d, s in B["continuous"]["exness"]["dev_2020-01_to_2024-12_trades"]
    ],
)
B["price_histdata_vs_exness_dev"] = price_cmp(
    hb, exb, 1, pd.Timestamp("2020-01-14"), pd.Timestamp("2024-12-31")
)
B["price_histdata_vs_exness_2025"] = price_cmp(
    hb, exb, 1, pd.Timestamp("2025-01-01"), pd.Timestamp("2026-12-31")
)
B["exness_spread_by_year"] = spread_info("BRENT")
res["BRENT_SEASONALITY"] = B


def strip(o):
    if isinstance(o, dict):
        return {k: strip(v) for k, v in o.items() if k != "_trades"}
    return o


(OUT / "energy_results.json").write_text(
    json.dumps(strip(res), indent=2, default=str) + "\n"
)
print("done")
