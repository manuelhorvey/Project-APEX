"""One-shot holdout (2025-01-01 -> end) for nominated fixed configs, with pre-declared stress variants.
Also: fixed-config development OOS of the same configs under cost/financing stress, benchmarks on holdout."""

from __future__ import annotations
import json, sys
from pathlib import Path
from multiprocessing import Pool
import numpy as np, pandas as pd

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import run_dev as R
import post as P
from apexbt import BuyAndHoldStrategy, T03HistoricalMeanStrategy, load_universe

OUT = HERE / "results"
BPD = {"D1": 1, "H4": 6, "H1": 24, "M15": 96}
CONTAM = {"T09", "T01", "T02"}


def stats(eq, tr, sk):
    m = R.perf(eq)
    pn = np.array([t.net_pnl_usd for t in tr])
    pf = float(pn[pn > 0].sum() / abs(pn[pn < 0].sum())) if (pn < 0).any() else None
    return {
        **m,
        "trades": len(tr),
        "profit_factor": pf,
        "win_rate": float((pn > 0).mean()) if len(pn) else 0.0,
        "costs_usd": float(
            sum(t.spread_slippage_cost_usd + t.commission_usd for t in tr)
        ),
        "swaps_usd": float(sum(t.swap_usd for t in tr)),
        "skipped": sk,
        "skipped_total": int(sum(sk.values())),
        "roll5_dd": R.rolling_dd(eq, 5) if len(eq) else 0.0,
        "roll20_dd": R.rolling_dd(eq, 20) if len(eq) else 0.0,
    }


def job(nom):
    tf, prof, fam, cfg = nom["tf"], nom["profile"], nom["family"], nom["modal_cfg"]
    df = load_universe(["BTCUSD"], tf)["BTCUSD"]
    b = R.build(fam, tf)
    res = {
        "profile": prof,
        "tf": tf,
        "family": fam,
        "cfg": cfg,
        "holdout_label": "partially contaminated (viewed at Gate 3)"
        if fam in CONTAM
        else "clean (not viewed before)",
        "dev_fixed": {},
        "holdout": {},
    }
    variants = [
        ("base", 0.15, 1.0),
        ("cost1.5x", 0.15, 1.5),
        ("cost2.0x", 0.15, 2.0),
        ("swap5", 0.05, 1.0),
        ("swap25", 0.25, 1.0),
    ]
    lab = P.regime_labels(tf)
    for nm, sw, st in variants:
        eq, tr, sk = P.run_fixed_wf(
            tf, prof, lambda: b(cfg), swap=sw, stress=st, data=df
        )
        res["dev_fixed"][nm] = stats(eq, tr, sk)
        if nm == "base":
            res["dev_fixed_regime"] = P.regime_breakdown(eq, lab)
            eq.to_frame("equity").to_parquet(
                OUT / f"eq_devfixed_{prof}_{tf}_{fam}.parquet"
            )
        eq, tr, sk = P.run_holdout(
            tf, prof, lambda: b(cfg), swap=sw, stress=st, data=df
        )
        res["holdout"][nm] = stats(eq, tr, sk)
        if nm == "base":
            res["holdout_regime"] = P.regime_breakdown(eq, lab)
            eq.to_frame("equity").to_parquet(
                OUT / f"eq_holdout_{prof}_{tf}_{fam}.parquet"
            )
        with open(HERE / "ledgers" / "holdout_and_stress.jsonl", "a") as fh:
            fh.write(
                json.dumps(
                    {
                        "profile": prof,
                        "tf": tf,
                        "family": fam,
                        "cfg": cfg,
                        "variant": nm,
                        "dev_fixed_sharpe": res["dev_fixed"][nm]["sharpe"],
                        "holdout_sharpe": res["holdout"][nm]["sharpe"],
                    },
                    default=str,
                )
                + "\n"
            )
    return res


def bench(args):
    prof, tf = args
    df = load_universe(["BTCUSD"], tf)["BTCUSD"]
    bpd = BPD[tf]
    out = {}
    for nm, fac in (
        (
            "T03",
            lambda: T03HistoricalMeanStrategy(
                min_history_bars=252 * bpd,
                rebalance_every_bars=21 * bpd,
                stop_atr_mult=2.0,
            ),
        ),
        ("BUY_HOLD_UNSTOPPED", lambda: BuyAndHoldStrategy()),
        ("T01", lambda: R.build("T01", tf)(R.grids(tf)["T01"][0])),
    ):
        eq, tr, sk = P.run_fixed_wf(tf, prof, fac, data=df)
        out[nm + "_dev"] = {**R.perf(eq), "trades": len(tr), "skipped": sk}
        eq, tr, sk = P.run_holdout(tf, prof, fac, data=df)
        out[nm + "_holdout"] = {**R.perf(eq), "trades": len(tr), "skipped": sk}
    for nm, (a, b_) in (
        ("dev", (P.folds_for(tf, df)[0][0], P.folds_for(tf, df)[-1][1])),
        ("holdout", (R.HOLDOUT, df.ts.iloc[-1])),
    ):
        seg = df[(df.ts >= a) & (df.ts <= b_)]
        px = pd.Series(seg.close.values, index=pd.DatetimeIndex(seg.ts))
        out["SPOT_BH_" + nm] = {
            **R.perf(px / px.iloc[0] * 500.0),
            "price_start": float(px.iloc[0]),
            "price_end": float(px.iloc[-1]),
        }
    return f"{prof}_{tf}", out


if __name__ == "__main__":
    noms = json.loads((OUT / "nominations.json").read_text())["nominations"]
    flat = [n for v in noms.values() for n in v]
    lock = OUT / "holdout_results.json"
    if lock.exists():
        sys.exit("holdout already evaluated; refusing to re-run")
    results = []
    with Pool(2) as pool:
        for r in pool.imap_unordered(job, flat):
            results.append(r)
            print(
                r["profile"],
                r["tf"],
                r["family"],
                "dev fixed SR %.3f" % r["dev_fixed"]["base"]["sharpe"],
                "holdout SR %.3f ret %.2f%%"
                % (
                    r["holdout"]["base"]["sharpe"],
                    100 * r["holdout"]["base"]["total_return"],
                ),
                flush=True,
            )
        benches = dict(
            pool.map(
                bench,
                [(p, t) for p in ("cent", "std") for t in ("D1", "H4", "H1", "M15")],
            )
        )
    lock.write_text(json.dumps(results, indent=1, default=str))
    (OUT / "benchmarks.json").write_text(json.dumps(benches, indent=1, default=str))
