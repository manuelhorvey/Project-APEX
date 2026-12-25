"""Development-only fixed-config parameter sensitivity for nominated families + T09 replication at 5% financing."""

import json, sys
from pathlib import Path
from multiprocessing import Pool
import numpy as np

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import analyze_dev as A
import run_dev as R


def sens(args):
    prof, tf, fam = args
    led = A.ledger_for(f"sens_{prof}_{tf}_{fam}")
    rows = []
    for cfg in R.grids(tf)[fam]:
        eq, tr, sk, m = A.fixed_eval(tf, prof, fam, cfg, led=led)
        rows.append(
            {
                "cfg": cfg,
                "sharpe": m["sharpe"],
                "total_return": m["total_return"],
                "max_dd": m["max_dd"],
                "trades": len(tr),
            }
        )
    return f"{prof}_{tf}_{fam}", rows


def repl(args):
    prof, tf = args
    tag = f"{prof}_{tf}_T09_swap5"
    R.run_job((prof, tf, "T09", 0.05))
    p = A.OUT / "dev" / f"{tag}.json"
    d = json.loads(p.read_text())
    return tag, {
        "sharpe": d["metrics"]["sharpe"],
        "total_return": d["metrics"]["total_return"],
        "max_dd": d["metrics"]["max_dd"],
        "trades": d["trades"],
        "skipped_total": d["skipped_total"],
    }


if __name__ == "__main__":
    jobs = [
        ("cent", "H4", "VOLEXP_EXITS"),
        ("cent", "H4", "ROC_EXITS"),
        ("cent", "H1", "VOL_EXP"),
        ("cent", "H1", "C1_T09_SMA"),
        ("cent", "H4", "T09"),
        ("cent", "D1", "T09"),
        ("cent", "H1", "T09"),
    ]
    res = {}
    with Pool(2) as pool:
        for k, rows in pool.imap_unordered(sens, jobs):
            sh = [x["sharpe"] for x in rows]
            res[k] = {
                "rows": rows,
                "n": len(rows),
                "share_positive": float(np.mean([s > 0 for s in sh])),
                "min": min(sh),
                "max": max(sh),
                "median": float(np.median(sh)),
            }
            print(
                k,
                len(rows),
                "pos share",
                round(res[k]["share_positive"], 2),
                "range",
                round(min(sh), 2),
                round(max(sh), 2),
                flush=True,
            )
            (A.OUT / "param_sensitivity_nominated.json").write_text(
                json.dumps(res, indent=1, default=str)
            )
        rep = {}
        for tag, d in pool.imap_unordered(
            repl,
            [("cent", t) for t in ("D1", "H4", "H1")]
            + [("std", t) for t in ("D1", "H4", "H1")],
        ):
            rep[tag] = d
            print(tag, d, flush=True)
        (A.OUT / "t09_replication_swap5.json").write_text(
            json.dumps(rep, indent=1, default=str)
        )
