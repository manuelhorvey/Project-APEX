import json, glob, sys
from pathlib import Path
import numpy as np, pandas as pd

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import post as P

led_rows = []
srs = []
for f in glob.glob(str(HERE / "ledgers" / "dev_*.jsonl")):
    for l in open(f):
        d = json.loads(l)
        led_rows.append(d)
        if d["split"] == "in_sample":
            srs.append(d["sharpe_per_bar"])
# per-bar sharpe variance -> daily? DSR uses daily returns, so variance of daily sharpe across trials.
# ledger sharpe_per_bar is per bar of that timeframe; convert to daily: sr_daily = sr_ann/sqrt(365)
sr_daily = [
    d["sharpe_annual"] / np.sqrt(365) for d in led_rows if d["split"] == "in_sample"
]
var_daily = float(np.var(sr_daily, ddof=1))
n_here = len(led_rows)
print("ledger rows", n_here, "IS rows", len(sr_daily), "var daily sr", var_daily)
out = {"ledger_rows_here": n_here, "sr_var_daily_is": var_daily, "rows": []}
for f in sorted(glob.glob(str(HERE / "results" / "dev" / "*_swap15.json"))):
    d = json.load(open(f))
    eq = pd.read_parquet(f.replace(".json", "_eq.parquet"))["equity"]
    if d["trades"] == 0:
        continue
    a = P.dsr_daily(eq, 342 + n_here, var_daily)
    b = P.dsr_daily(eq, n_here, var_daily)
    c = P.dsr_daily(eq, 342 + n_here, None)
    out["rows"].append(
        {
            "profile": d["profile"],
            "tf": d["tf"],
            "family": d["family"],
            "sharpe": d["metrics"]["sharpe"],
            "dsr_combined": a["dsr"],
            "dsr_own": b["dsr"],
            "dsr_combined_defaultvar": c["dsr"],
            "emax_comb": a.get("expected_max_sr_annual"),
        }
    )
    print(
        d["profile"],
        d["tf"],
        d["family"].ljust(14),
        round(d["metrics"]["sharpe"], 3),
        "DSRcomb %.3f DSRown %.3f DSRdef %.3f" % (a["dsr"], b["dsr"], c["dsr"]),
        "emax",
        round(a.get("expected_max_sr_annual", 0), 2),
    )
(HERE / "results" / "dsr_dev.json").write_text(json.dumps(out, indent=1))
