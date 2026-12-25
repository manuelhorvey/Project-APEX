import json, glob, sys
from pathlib import Path
import numpy as np, pandas as pd

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import post as P

rows = []
partial = 0
for f in glob.glob(str(HERE / "ledgers" / "**" / "*.jsonl"), recursive=True):
    n = 0
    for l in open(f):
        if not l.strip():
            continue
        d = json.loads(l)
        n += 1
        if "partial_aborted" in f:
            partial += 1
            continue
        rows.append((f, d))
ledger_total = len(rows) + partial
dev_rows = [d for f, d in rows if Path(f).name.startswith("dev_")]
stress_rows = [d for f, d in rows if Path(f).name == "holdout_and_stress.jsonl"]
sr_daily = [
    d["sharpe_annual"] / np.sqrt(365)
    for d in dev_rows
    if d.get("split") == "in_sample" and d.get("sharpe_annual") is not None
]
var_daily = float(np.var(sr_daily, ddof=1))
n_comb = 342 + ledger_total
print(
    "ledger rows total",
    ledger_total,
    "partial_aborted",
    partial,
    "dev rows",
    len(dev_rows),
    "holdout/stress rows",
    len(stress_rows),
    "combined N",
    n_comb,
    "var",
    var_daily,
)
out = {
    "gate3_t09_trials": 342,
    "btc_ledger_rows": ledger_total,
    "partial_aborted_rows": partial,
    "n_trials_combined": n_comb,
    "sr_var_daily_is": var_daily,
    "rows": [],
}
res = json.load(open(HERE / "results" / "holdout_results.json"))
for r in res:
    key = f"{r['profile']}_{r['tf']}_{r['family']}"
    eqd = pd.read_parquet(HERE / "results" / f"eq_devfixed_{key}.parquet")["equity"]
    eqw = pd.read_parquet(HERE / "results" / "dev" / f"{key}_swap15_eq.parquet")[
        "equity"
    ]
    eqh = pd.read_parquet(HERE / "results" / f"eq_holdout_{key}.parquet")["equity"]
    row = {"key": key}
    for nm, eq in (("wf_stitched", eqw), ("dev_fixed", eqd), ("holdout", eqh)):
        a = P.dsr_daily(eq, n_comb, var_daily)
        b = P.dsr_daily(eq, ledger_total, var_daily)
        c = P.dsr_daily(eq, n_comb, None)
        row[nm] = {
            "sharpe": a.get("sr_annual"),
            "dsr_combined": a["dsr"],
            "dsr_own": b["dsr"],
            "dsr_combined_defaultvar": c["dsr"],
            "emax_comb": a.get("expected_max_sr_annual"),
        }
    out["rows"].append(row)
    print(
        key,
        {
            nm: (
                round(v["sharpe"], 3),
                round(v["dsr_combined"], 4),
                round(v["dsr_combined_defaultvar"], 3),
            )
            for nm, v in row.items()
            if nm != "key"
        },
    )
# T09 reference cells (dev walk-forward, not nominated)
for key in ("cent_D1_T09", "cent_H4_T09", "cent_H1_T09"):
    eqw = pd.read_parquet(HERE / "results" / "dev" / f"{key}_swap15_eq.parquet")[
        "equity"
    ]
    a = P.dsr_daily(eqw, n_comb, var_daily)
    c = P.dsr_daily(eqw, n_comb, None)
    out["rows"].append(
        {
            "key": key,
            "wf_stitched": {
                "sharpe": a.get("sr_annual"),
                "dsr_combined": a["dsr"],
                "dsr_combined_defaultvar": c["dsr"],
            },
        }
    )
    print(key, round(a["sr_annual"], 3), round(a["dsr"], 5), round(c["dsr"], 3))
(HERE / "results" / "dsr_final.json").write_text(json.dumps(out, indent=1, default=str))
