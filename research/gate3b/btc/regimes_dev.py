import json, glob, sys
from pathlib import Path
import pandas as pd

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import post as P

lab = P.regime_labels("D1")
out = {}
for f in sorted(glob.glob(str(HERE / "results" / "dev" / "*_swap15.json"))):
    d = json.load(open(f))
    if d["trades"] == 0:
        continue
    eq = pd.read_parquet(f.replace(".json", "_eq.parquet"))["equity"]
    rb = P.regime_breakdown(eq, lab)
    key = f"{d['profile']}_{d['tf']}_{d['family']}"
    out[key] = rb
    if d["metrics"]["sharpe"] > 0.5:
        print(
            key.ljust(28),
            " ".join(
                f"{k}:{v['sharpe']:.2f}/{v['sum_ret_pct']:.1f}%/{v['days']}d"
                for k, v in rb.items()
            ),
        )
(HERE / "results" / "regimes_dev.json").write_text(json.dumps(out, indent=1))
