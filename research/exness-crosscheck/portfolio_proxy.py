from pathlib import Path

"""Proxy cross-check of PORTFOLIO_EQW_M6: equal-weight (25% each) daily returns of its four slots,
reference sources vs Exness. Not the full M6 simulation (quarterly weights, 0.5% slot risk, limits, breaker)."""
import sys, json, math
import numpy as np, pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
import crosscheck as cc

reg = cc.build_shadow_candidates_registry()
slots = {
    "T09_BTC_H4_CENT": None,
    "P1_XAUUSD_T09_H4_CENT": None,
    "P1_NZDJPY_SQZ_H4_STD": "USDJPY",
    "P2_BTCUSD_ROC_H4_CENT": None,
}
out = {}
daily = {"reference": {}, "exness": {}}
for cid, aux in slots.items():
    c = cc.CANDS[cid]
    spec = reg.get(cid)
    sym, tf = c["sym"], c["tf"]
    ex = cc.load(cc.E / sym / f"{sym}_{tf}.parquet")
    rf = cc.load(cc.ref_path(sym, tf))
    st = cc.first_true_tf(ex, tf)
    end = min(ex.ts.iloc[-1], rf.ts.iloc[-1])
    for lab, df in (("reference", rf), ("exness", ex)):
        df = df[(df.ts >= st) & (df.ts <= end)].reset_index(drop=True)
        data = {sym: df}
        if aux:
            ax = (
                cc.load(cc.E / aux / f"{aux}_{tf}.parquet")
                if lab == "exness"
                else cc.load(cc.ref_path(aux, tf))
            )
            data[aux] = ax[(ax.ts >= st) & (ax.ts <= end)].reset_index(drop=True)
        eq, tr = cc.run(spec, data, sym)
        s = eq.set_index("ts").equity.resample("1D").last().ffill()
        daily[lab][cid] = s.pct_change()
res = {}
for win, (a, b) in {
    "dev": ("2021-11-02", "2024-12-31"),
    "holdout_2025_latest_already_viewed": ("2025-01-01", "2026-11-13"),
}.items():
    res[win] = {}
    for lab in ("reference", "exness"):
        df = pd.DataFrame(daily[lab]).loc[a:b].fillna(0.0)
        r = df.mean(axis=1)
        eqv = (1 + r).cumprod()
        dd = float((eqv / eqv.cummax() - 1).min())
        res[win][lab] = dict(
            sharpe=round(float(r.mean() / r.std(ddof=1) * math.sqrt(365)), 4),
            total_return_pct=round(float(eqv.iloc[-1] - 1) * 100, 3),
            max_dd_pct=round(dd * 100, 3),
            days=len(r),
        )
    a_ = pd.DataFrame(daily["reference"]).loc[a:b].fillna(0).mean(axis=1)
    b_ = pd.DataFrame(daily["exness"]).loc[a:b].fillna(0).mean(axis=1)
    res[win]["daily_return_corr"] = round(float(a_.corr(b_)), 4)
    print(win, res[win])
json.dump(
    res, open(Path(__file__).resolve().parent / "portfolio_proxy.json", "w"), indent=2
)
