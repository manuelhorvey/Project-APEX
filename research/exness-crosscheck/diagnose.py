from pathlib import Path
import sys, json
import pandas as pd, numpy as np

sys.argv = [sys.argv[0]]
sys.path.insert(0, str(Path(__file__).resolve().parent))
import crosscheck as cc

reg = cc.build_shadow_candidates_registry()


def trades_df(tr):
    return pd.DataFrame(
        [
            dict(
                entry=pd.Timestamp(t.entry_ts),
                exit=pd.Timestamp(t.exit_ts),
                side=cc.side_val(t),
                pnl=float(t.net_pnl_usd),
                lots=float(t.lots),
                risk=float(t.initial_risk_usd),
                stop=float(t.stop_price),
                cost=float(t.spread_slippage_cost_usd),
                reason=t.exit_reason,
                ep=t.entry_price,
                xp=t.exit_price,
                tag=t.tag,
            )
            for t in tr
        ]
    )


out = {}
for cid in ["P3_USDJPY_ORBASIA_M15_STD", "T09_BTC_H4_CENT", "P1_NZDJPY_SQZ_H4_STD"]:
    c = cc.CANDS[cid]
    spec = reg.get(cid)
    sym, tf = c["sym"], c["tf"]
    ex = cc.load(cc.E / sym / f"{sym}_{tf}.parquet")
    rf = cc.load(cc.ref_path(sym, tf))
    st = cc.first_true_tf(ex, tf)
    end = min(ex.ts.iloc[-1], rf.ts.iloc[-1])
    ex = ex[(ex.ts >= st) & (ex.ts <= end)].reset_index(drop=True)
    rf = rf[(rf.ts >= st) & (rf.ts <= end)].reset_index(drop=True)
    _, tr_r = cc.run(spec, {sym: rf}, sym)
    _, tr_e = cc.run(spec, {sym: ex}, sym)
    a = trades_df(tr_r)
    b = trades_df(tr_e)
    print("=====", cid)
    for name, (t0, t1) in {
        "dev": (pd.Timestamp("2021-01-01", tz="UTC"), cc.DEV_END),
        "hold": (cc.HOLDOUT, end),
    }.items():
        aa = a[(a.entry >= t0) & (a.entry <= t1)]
        bb = b[(b.entry >= t0) & (b.entry <= t1)]
        print(
            name,
            "ref pnl by year",
            aa.groupby(aa.entry.dt.year).pnl.sum().round(1).to_dict(),
            "n",
            len(aa),
        )
        print(
            name,
            "exn pnl by year",
            bb.groupby(bb.entry.dt.year).pnl.sum().round(1).to_dict(),
            "n",
            len(bb),
        )
        print(name, "ref reasons", aa.reason.value_counts().to_dict())
        print(name, "exn reasons", bb.reason.value_counts().to_dict())
        m = aa.merge(bb, on=["entry", "side"], suffixes=("_r", "_e"))
        m["dpnl"] = m.pnl_e - m.pnl_r
        print(
            name,
            "matched",
            len(m),
            "sum pnl matched ref",
            round(m.pnl_r.sum(), 1),
            "exn",
            round(m.pnl_e.sum(), 1),
            "exit reason differs",
            int((m.reason_r != m.reason_e).sum()),
        )
        big = m.reindex(m.dpnl.abs().sort_values(ascending=False).index).head(6)
        print(
            big[
                [
                    "entry",
                    "side",
                    "pnl_r",
                    "pnl_e",
                    "lots_r",
                    "lots_e",
                    "risk_r",
                    "risk_e",
                    "stop_r",
                    "stop_e",
                    "reason_r",
                    "reason_e",
                    "xp_r",
                    "xp_e",
                ]
            ].to_string()
        )
        print(
            name,
            "lots ratio e/r distribution",
            (m.lots_e / m.lots_r).round(2).value_counts().to_dict(),
            "pnl per lot ref",
            round((m.pnl_r / m.lots_r).sum(), 1),
            "exn",
            round((m.pnl_e / m.lots_e).sum(), 1),
        )
        print(
            name,
            "median lots ref",
            aa.lots.median(),
            "exn",
            bb.lots.median(),
            "median risk ref",
            round(aa.risk.median(), 2),
            "exn",
            round(bb.risk.median(), 2),
        )
        only_r = aa.merge(
            bb[["entry", "side", "pnl"]],
            on=["entry", "side"],
            how="left",
            indicator=True,
            suffixes=("", "_b"),
        )
        only_r = only_r[only_r._merge == "left_only"]
        only_e = bb.merge(
            aa[["entry", "side", "pnl"]],
            on=["entry", "side"],
            how="left",
            indicator=True,
            suffixes=("", "_a"),
        )
        only_e = only_e[only_e._merge == "left_only"]
        print(
            name,
            "only ref",
            len(only_r),
            "pnl",
            round(only_r.pnl.sum(), 1),
            " only exn",
            len(only_e),
            "pnl",
            round(only_e.pnl.sum(), 1),
        )
