"""Gate 3B BTC: development-only analysis (no holdout touched).
Family table, benchmarks, parameter sensitivity (fixed-config stitched OOS), DSR, replication at 5% swap."""

from __future__ import annotations
import json, glob, sys, collections
from multiprocessing import Pool
from pathlib import Path
import numpy as np, pandas as pd

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import run_dev as R
import post as P
from apexbt import (
    BuyAndHoldStrategy,
    T03HistoricalMeanStrategy,
    load_universe,
    TrialsLedger,
)

OUT = HERE / "results"
TFS = ["D1", "H4", "H1", "M15"]
HORIZON = {"D1": "swing", "H4": "swing", "H1": "intraday", "M15": "intraday"}
DATA = {}


def data(tf):
    if tf not in DATA:
        DATA[tf] = load_universe(["BTCUSD"], tf)["BTCUSD"]
    return DATA[tf]


def ledger_for(name):
    return TrialsLedger(HERE / "ledgers" / f"post_{name}.jsonl")


def fixed_eval(
    tf, prof, fam, cfg, swap=0.15, stress=1.0, led=None, split="sensitivity"
):
    b = R.build(fam, tf)
    eq, tr, sk = P.run_fixed_wf(
        tf, prof, lambda: b(cfg), swap=swap, stress=stress, data=data(tf)
    )
    m = R.perf(eq)
    if led is not None:
        led.records  # noqa
        rec = {
            "tf": tf,
            "profile": prof,
            "family": fam,
            "cfg": cfg,
            "swap": swap,
            "stress": stress,
            "split": split,
            "sharpe": m["sharpe"],
            "total_return": m["total_return"],
        }
        with open(led.path, "a") as fh:
            fh.write(json.dumps(rec, default=str) + "\n")
    return eq, tr, sk, m


def bench_job(args):
    prof, tf = args
    df = data(tf)
    bpd = {"D1": 1, "H4": 6, "H1": 24, "M15": 96}[tf]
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
    ):
        eq, tr, sk = P.run_fixed_wf(tf, prof, fac, data=df)
        m = R.perf(eq)
        out[nm] = {**m, "trades": len(tr), "skipped": sk}
    # spot buy and hold (price)
    folds = P.folds_for(tf, df)
    a, b = folds[0][0], folds[-1][1]
    seg = df[(df.ts >= a) & (df.ts <= b)]
    px = pd.Series(seg.close.values, index=pd.DatetimeIndex(seg.ts))
    out["SPOT_BH"] = R.perf(px / px.iloc[0] * 500)
    out["SPOT_BH"]["price_start"] = float(px.iloc[0])
    out["SPOT_BH"]["price_end"] = float(px.iloc[-1])
    out["oos_start"] = str(a)
    out["oos_end"] = str(b)
    out["FLAT"] = {"sharpe": 0.0, "total_return": 0.0}
    return prof, tf, out


def sens_job(args):
    prof, tf, fam = args
    led = ledger_for(f"sens_{prof}_{tf}_{fam}")
    rows = []
    for cfg in R.grids(tf)[fam]:
        eq, tr, sk, m = fixed_eval(tf, prof, fam, cfg, led=led)
        rows.append(
            {
                "cfg": cfg,
                "sharpe": m["sharpe"],
                "total_return": m["total_return"],
                "max_dd": m["max_dd"],
                "trades": len(tr),
                "skipped": int(sum(sk.values())),
            }
        )
    return prof, tf, fam, rows


def repl_job(args):
    prof, tf = args
    # independent T09 replication at Gate 3 financing (5%) using the walk-forward runner path
    tag = f"{prof}_{tf}_T09_swap5"
    R.run_job((prof, tf, "T09", 0.05))
    p = OUT / "dev" / f"{tag}.json"
    return tag, json.loads(p.read_text()) if p.exists() else None


if __name__ == "__main__":
    mode = sys.argv[1]
    if mode == "bench":
        res = {}
        with Pool(2) as pool:
            for prof, tf, out in pool.imap_unordered(
                bench_job, [(p, t) for p in ("cent", "std") for t in TFS]
            ):
                res[f"{prof}_{tf}"] = out
                print(
                    prof,
                    tf,
                    {
                        k: round(v.get("sharpe", 0), 3)
                        for k, v in out.items()
                        if isinstance(v, dict)
                    },
                    flush=True,
                )
        (OUT / "benchmarks.json").write_text(json.dumps(res, indent=1, default=str))
    elif mode == "repl":
        res = {}
        with Pool(2) as pool:
            for tag, d in pool.imap_unordered(
                repl_job,
                [("cent", t) for t in ("D1", "H4", "H1")]
                + [("std", t) for t in ("D1", "H4", "H1")],
            ):
                if d:
                    res[tag] = {
                        "sharpe": d["metrics"]["sharpe"],
                        "total_return": d["metrics"]["total_return"],
                        "max_dd": d["metrics"]["max_dd"],
                        "trades": d["trades"],
                        "skipped": d["skipped"],
                    }
                print(tag, res.get(tag), flush=True)
        (OUT / "t09_replication_swap5.json").write_text(
            json.dumps(res, indent=1, default=str)
        )
    elif mode == "sens":
        tfs = sys.argv[2].split(",")
        jobs = []
        for tf in tfs:
            for fam in R.grids(tf):
                for pk in ("cent", "std"):
                    if (OUT / "dev" / f"{pk}_{tf}_{fam}_swap15.json").exists():
                        jobs.append((pk, tf, fam))
        res = {}
        with Pool(2) as pool:
            for prof, tf, fam, rows in pool.imap_unordered(sens_job, jobs):
                res[f"{prof}_{tf}_{fam}"] = rows
                sh = [r["sharpe"] for r in rows]
                print(
                    prof,
                    tf,
                    fam,
                    len(rows),
                    "pos share",
                    round(float(np.mean([s > 0 for s in sh])), 2),
                    "range",
                    round(min(sh), 2),
                    round(max(sh), 2),
                    flush=True,
                )
                (OUT / "param_sensitivity.json").write_text(
                    json.dumps(res, indent=1, default=str)
                )
