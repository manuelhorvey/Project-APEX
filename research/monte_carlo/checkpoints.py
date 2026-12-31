"""Demo checkpoint distributions at 30/60/90 days: equity percentiles and
probability that a no-edge portfolio beats the backtest-scenario median, etc."""

import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import monte_carlo_lib as mc  # noqa: E402
import numpy as np  # noqa: E402

df, meta = mc.load_trades(HERE / "inputs")
mc.BOOK_MEAN_R = np.array([df[df.book == i].R.mean() for i in range(8)])
out = {}
store = {}
for scen in ("base", "haircut50", "noedge"):
    rng = np.random.default_rng(77)
    res = []
    for _ in range(10000):
        idx, e, x = mc.gen_block_path(df, rng, 365.25, 20)
        tr, b, ee, R = mc.build_trades(idx, e, x, df)
        rov = mc.scenario_R(scen, b, ee, R)
        res.append(mc.simulate_path(tr, 365.25, 0.01, rov))
    store[scen] = res
    out[scen] = {}
    for m, days in ((1, 30), (2, 60), (3, 90)):
        a = np.array([r["snaps"][m] for r in res])
        out[scen][f"d{days}"] = {
            f"p{q}": float(np.percentile(a, q)) for q in (5, 10, 25, 50, 75, 90, 95)
        }
        out[scen][f"d{days}"]["mean"] = float(a.mean())
        out[scen][f"d{days}"]["prob_loss"] = float((a < mc.START_EQUITY).mean())
# discrimination: share of no-edge paths below the base p10 / p25 at each
# checkpoint, and base paths below the no-edge median
for m, days in ((1, 30), (2, 60), (3, 90)):
    base = np.array([r["snaps"][m] for r in store["base"]])
    ne = np.array([r["snaps"][m] for r in store["noedge"]])
    hc = np.array([r["snaps"][m] for r in store["haircut50"]])
    b10, b25 = np.percentile(base, [10, 25])
    out[f"discrimination_d{days}"] = {
        "base_p10_equity": float(b10),
        "base_p25_equity": float(b25),
        "prob_noedge_below_base_p10": float((ne < b10).mean()),
        "prob_noedge_below_base_p25": float((ne < b25).mean()),
        "prob_haircut_below_base_p10": float((hc < b10).mean()),
        "prob_base_below_start": float((base < mc.START_EQUITY).mean()),
        "prob_noedge_below_start": float((ne < mc.START_EQUITY).mean()),
    }
# per-trade R thresholds using the R distribution of the window, sd
json.dump(out, (HERE / "results" / "checkpoints.json").open("w"), indent=1)
print(json.dumps(out, indent=1))
