import os
import sys, json
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]  # repository root
import numpy as np, pandas as pd

sys.path.insert(0, str(REPO / "research" / "gate3b" / "energy"))
import common as C
from run_discovery import get_family_specs
from apexbt.validation import run_walk_forward

E = (
    Path(
        os.environ.get(
            "APEX_EXNESS_DATA", REPO.parent / "apex-research" / "exness-data"
        )
    )
    / "parquet"
)
H = pd.Timestamp("2025-01-01", tz="UTC")


def exness(sym):
    df = pd.read_parquet(E / sym / f"{sym}_D1.parquet")
    df["ts"] = pd.to_datetime(df.ts, utc=True)
    df = df[df.ts.dt.dayofweek < 5]
    df = C._clean_ohlc(df)
    df["spread"] = np.nan
    return df


def hist(sym):
    return C._clean_ohlc(
        pd.read_parquet(
            C.DATA_ROOT / "parquet" / "histdata" / sym / f"{sym}_D1.parquet"
        )
    )


def yahoo():
    return C._clean_ohlc(
        pd.read_parquet(C.DATA_ROOT / "parquet" / "yahoo" / "WTI" / "WTI_D1.parquet")
    )


def build(sym, fam, p):
    spec = next(s for s in get_family_specs(sym, "D1") if s["family"] == fam)
    return lambda: spec["builder"](p)


out = {}
for sym, fam, p, sources in (
    (
        "WTI",
        "T09_DONCHIAN",
        {"channels": [10, 20, 40, 60], "exit_mode": "fixed_2p5r"},
        {"histdata": hist("WTI"), "yahoo": yahoo(), "exness": exness("WTI")},
    ),
    (
        "BRENT",
        "REOPENED_ENERGY_SEASONALITY",
        {"exit_mode": "signal", "mode": "driving_seasonal"},
        {"histdata": hist("BRENT"), "exness": exness("BRENT")},
    ),
):
    b = build(sym, fam, p)
    out[sym] = {}
    for name, df in sources.items():
        dev = df[df.ts < H].reset_index(drop=True)
        if sym == "WTI" and name == "histdata":
            dev = df[df.ts < C.WTI_GAP_CUTOFF_TS].reset_index(drop=True)
        wf = run_walk_forward(
            data={sym: dev},
            profile=C.load_profiles()["exness-standard-cent"],
            bt_config=C.build_bt_config(sym, "D1", 1.0),
            val_config=C.wf_config_for("D1", holdout_start=None),
            strategy_builder=lambda _p: b(),
            param_grid={"_": [0]},
            ledger=None,
        )
        rows = []
        for f in wf.folds:
            eq = f.oos_result.equity_curve
            if not eq:
                continue
            r = C.equity_returns(eq)
            sr = (
                float(np.mean(r) / np.std(r, ddof=1) * np.sqrt(252))
                if len(r) > 5 and np.std(r) > 0
                else 0.0
            )
            rows.append(
                dict(
                    start=str(eq[0].ts)[:10],
                    end=str(eq[-1].ts)[:10],
                    sharpe=round(sr, 3),
                    ret_pct=round((eq[-1].equity_usd / eq[0].equity_usd - 1) * 100, 2),
                    trades=len(f.oos_result.trades),
                )
            )
        out[sym][name] = rows
        print(sym, name)
        for r_ in rows:
            print("   ", r_)
Path(__file__).resolve().parent / "energy_folds.json".write_text(
    json.dumps(out, indent=2)
)
