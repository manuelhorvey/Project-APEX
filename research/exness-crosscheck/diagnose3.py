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


for cid in ["P1_NZDJPY_SQZ_H4_STD"]:
    c = cc.CANDS[cid]
    spec = reg.get(cid)
    sym, tf = c["sym"], c["tf"]
    ex = cc.load(cc.E / sym / f"{sym}_{tf}.parquet")
    rf = cc.load(cc.ref_path(sym, tf))
    st = cc.first_true_tf(ex, tf)
    end = min(ex.ts.iloc[-1], rf.ts.iloc[-1])
    ex = ex[(ex.ts >= st) & (ex.ts <= end)].reset_index(drop=True)
    rf = rf[(rf.ts >= st) & (rf.ts <= end)].reset_index(drop=True)
    aux_e = cc.load(cc.E / "USDJPY/USDJPY_H4.parquet")
    aux_r = cc.load(cc.ref_path("USDJPY", "H4"))
    _, tr_r = cc.run(spec, {sym: rf, "USDJPY": aux_r}, sym)
    _, tr_e = cc.run(spec, {sym: ex, "USDJPY": aux_e}, sym)
    a = tdf(tr_r)
    b = tdf(tr_e)
    # tolerant match: same side, entry within 2 bars (8h)
    used = set()
    tol = 0
    exact = 0
    for _, r in a.iterrows():
        cand = [
            j
            for j, e in b.iterrows()
            if j not in used
            and e.side == r.side
            and abs((e.entry - r.entry).total_seconds()) <= 8 * 3600
        ]
        if cand:
            j = min(
                cand, key=lambda j: abs((b.loc[j, "entry"] - r.entry).total_seconds())
            )
            used.add(j)
            tol += 1
            if b.loc[j, "entry"] == r.entry:
                exact += 1
    print(
        "ref trades", len(a), "exn trades", len(b), "exact", exact, "within 2 bars", tol
    )
    ka = set(zip(a.entry, a.side))
    kb = set(zip(b.entry, b.side))
    print("ONLY REF")
    print(a[[(e, s) not in kb for e, s in zip(a.entry, a.side)]].to_string())
    print("ONLY EXN")
    print(b[[(e, s) not in ka for e, s in zip(b.entry, b.side)]].to_string())
# bar coverage differences
for sym in ["NZDJPY", "USDJPY"]:
    ex = cc.load(cc.E / f"{sym}/{sym}_H4.parquet")
    rf = cc.load(cc.ref_path(sym, "H4"))
    ex = ex[(ex.ts >= "2021-07-17") & (ex.ts <= "2026-11-13 20:00")]
    rf = rf[(rf.ts >= "2021-07-17") & (rf.ts <= "2026-11-13 20:00")]
    oe = sorted(set(ex.ts) - set(rf.ts))
    orf = sorted(set(rf.ts) - set(ex.ts))
    print(
        sym,
        "ex bars",
        len(ex),
        "ref bars",
        len(rf),
        "only ex",
        len(oe),
        "only ref",
        len(orf),
    )
    print("  only ex sample", [str(x) for x in oe[:15]])
    print("  only ref sample", [str(x) for x in orf[:15]])
    print(
        "  only ex by weekday",
        pd.Series([x.day_name() for x in oe]).value_counts().to_dict(),
    )
