import os
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]  # repository root
import numpy as np, pandas as pd

sys.path.insert(0, str(REPO / "research" / "gate3b" / "energy"))
import common as C
from run_discovery import get_family_specs
from run_evaluation import eval_single_run

E = (
    Path(
        os.environ.get(
            "APEX_EXNESS_DATA", REPO.parent / "apex-research" / "exness-data"
        )
    )
    / "parquet"
)
spec = next(
    s
    for s in get_family_specs("BRENT", "D1")
    if s["family"] == "REOPENED_ENERGY_SEASONALITY"
)
b = lambda: spec["builder"]({"exit_mode": "signal", "mode": "driving_seasonal"})
h = C._clean_ohlc(
    pd.read_parquet(C.DATA_ROOT / "parquet" / "histdata" / "BRENT" / "BRENT_D1.parquet")
)
e = pd.read_parquet(E / "BRENT" / "BRENT_D1.parquet")
e["ts"] = pd.to_datetime(e.ts, utc=True)
e = e[e.ts.dt.dayofweek < 5]
e = C._clean_ohlc(e)
e["spread"] = np.nan
for name, df in (("histdata", h), ("exness", e)):
    d = df[df.ts >= pd.Timestamp("2023-06-01", tz="UTC")].reset_index(drop=True)
    m, rets, trades, eq = eval_single_run(
        "BRENT",
        "exness-standard-cent",
        "D1",
        d,
        b,
        active_from=pd.Timestamp("2025-01-01", tz="UTC").to_pydatetime(),
    )
    print("==", name)
    for t in trades:
        print(
            str(t.entry_ts)[:16],
            str(t.exit_ts)[:16],
            t.side,
            "lots",
            t.lots,
            "entry",
            round(t.entry_price, 3),
            "exit",
            round(t.exit_price, 3),
            "stop",
            round(t.stop_price, 3),
            "pnl",
            round(t.net_pnl_usd, 2),
            t.exit_reason,
        )
    # equity around 2025 Feb-Jul
