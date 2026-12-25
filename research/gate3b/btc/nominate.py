import json, glob, collections
from pathlib import Path

HERE = Path(__file__).resolve().parent
HOR = {"D1": "swing", "H4": "swing", "H1": "intraday", "M15": "intraday"}
cells = []
for f in sorted(glob.glob(str(HERE / "results" / "dev" / "*_swap15.json"))):
    d = json.load(open(f))
    sk = d["skipped_total"]
    tr = d["trades"]
    rate = sk / (sk + tr) if sk + tr else 0.0
    sels = [json.dumps(x["selected"], sort_keys=True) for x in d["folds"]]
    c = collections.Counter(sels)
    top = max(c.values())
    tied = [s for s in c if c[s] == top]
    modal = tied[0]
    if len(tied) > 1:
        for s in reversed(sels):
            if s in tied:
                modal = s
                break
    cells.append(
        {
            "profile": d["profile"],
            "tf": d["tf"],
            "family": d["family"],
            "horizon": HOR[d["tf"]],
            "sharpe": d["metrics"]["sharpe"],
            "total_return": d["metrics"]["total_return"],
            "trades": tr,
            "skip_rate": rate,
            "modal_cfg": json.loads(modal),
            "modal_count": top,
        }
    )
noms = {}
for pk in ("cent", "std"):
    for h in ("swing", "intraday"):
        el = [
            c
            for c in cells
            if c["profile"] == pk
            and c["horizon"] == h
            and c["sharpe"] > 0.3
            and c["total_return"] > 0
            and c["trades"] >= 10
            and c["skip_rate"] < 0.5
        ]
        el.sort(key=lambda c: -c["sharpe"])
        noms[f"{pk}_{h}"] = el[:2]
        print(
            pk,
            h,
            [
                (c["tf"], c["family"], round(c["sharpe"], 3), c["modal_cfg"])
                for c in el[:4]
            ],
        )
(HERE / "results" / "nominations.json").write_text(
    json.dumps(
        {"rule": "NOMINATION_RULE.md", "nominations": noms, "cells": cells}, indent=1
    )
)
