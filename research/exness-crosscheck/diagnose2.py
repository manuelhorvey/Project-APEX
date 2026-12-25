from pathlib import Path
import sys
import pandas as pd, numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import crosscheck as cc

reg = cc.build_shadow_candidates_registry()


def tdf(tr):
    return pd.DataFrame(
        [
            dict(
                entry=pd.Timestamp(t.entry_ts),
                exit=pd.Timestamp(t.exit_ts),
                side=cc.side_val(t),
                pnl=round(float(t.net_pnl_usd), 2),
                lots=t.lots,
                reason=t.exit_reason,
            )
            for t in tr
        ]
    )


for cid in ["T09_BTC_H4_CENT", "P3_USDJPY_ORBASIA_M15_STD"]:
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
    a = tdf(tr_r)
    b = tdf(tr_e)
    print("=====", cid)
    ka = set(zip(a.entry, a.side))
    kb = set(zip(b.entry, b.side))
    ua = a[[(e, s) not in kb for e, s in zip(a.entry, a.side)]]
    ub = b[[(e, s) not in ka for e, s in zip(b.entry, b.side)]]
    print("ONLY REF")
    print(ua.to_string())
    print("ONLY EXNESS")
    print(ub.to_string())
    if cid == "T09_BTC_H4_CENT":
        m = a.merge(b, on=["entry", "side"], suffixes=("_r", "_e"))
        print(
            m[(m.entry >= "2022-12-25") & (m.entry <= "2023-01-10")][
                ["entry", "exit_r", "exit_e", "pnl_r", "pnl_e", "reason_r", "reason_e"]
            ].to_string()
        )
        # trades overlapping 2023
        print("ref trades touching 2023")
        print(
            a[(a.exit >= "2023-01-01") & (a.entry < "2024-01-01")][
                ["entry", "exit", "side", "pnl", "reason"]
            ].to_string()
        )
        print("exn trades touching 2023")
        print(
            b[(b.exit >= "2023-01-01") & (b.entry < "2024-01-01")][
                ["entry", "exit", "side", "pnl", "reason"]
            ].to_string()
        )
