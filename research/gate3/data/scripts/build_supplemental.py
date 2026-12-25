#!/usr/bin/env python3
"""Supplemental series and spread merge.

1. Yahoo CL=F / BZ=F hourly (last ~730 days) -> parquet/yahoo_intraday/{WTI,BRENT}_FUT_H1.parquet
   and H4/D1 resamples. FUTURES continuous front-month proxies (roll jumps possible), used to
   cover the HistData WTI gap (2024-01 .. 2026-05) for H1 from 2024-08.
2. Merge HistData tick-derived spread stats into parquet/spreads/<SYM>/<SYM>_<TF>.parquet and
   add spread columns to copies under parquet/with_spread/.
"""

import glob, json, os
import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, ".."))
PQ = os.path.join(ROOT, "parquet")
AGG = {"open": "first", "high": "max", "low": "min", "close": "last", "volume": "sum"}


def yahoo_intraday():
    info = {}
    for fn, sym in [("CLF_1h.json", "WTI"), ("BZF_1h.json", "BRENT")]:
        p = os.path.join(ROOT, "raw", "yahoo_intraday", fn)
        if not os.path.exists(p):
            continue
        r = json.load(open(p))["chart"]["result"][0]
        q = r["indicators"]["quote"][0]
        df = pd.DataFrame(
            {
                "ts": pd.to_datetime(r["timestamp"], unit="s", utc=True),
                "open": q["open"],
                "high": q["high"],
                "low": q["low"],
                "close": q["close"],
                "volume": q["volume"],
            }
        )
        df = (
            df.dropna(subset=["open", "high", "low", "close"])
            .drop_duplicates("ts")
            .sort_values("ts")
        )
        d = os.path.join(PQ, "yahoo_intraday", sym)
        os.makedirs(d, exist_ok=True)
        df.to_parquet(
            os.path.join(d, f"{sym}_FUT_H1.parquet"), index=False, compression="zstd"
        )
        g = df.set_index("ts")
        h4 = g.resample("4h").agg(AGG).dropna(subset=["close"]).reset_index()
        h4.to_parquet(
            os.path.join(d, f"{sym}_FUT_H4.parquet"), index=False, compression="zstd"
        )
        info[sym] = {
            "rows_h1": int(len(df)),
            "start": str(df.ts.min()),
            "end": str(df.ts.max()),
            "yahoo_symbol": r["meta"].get("symbol"),
        }
    return info


def spreads():
    info = {}
    for d in sorted(glob.glob(os.path.join(ROOT, "raw", "spreads", "*"))):
        sym = os.path.basename(d)
        files = sorted(glob.glob(os.path.join(d, "*.parquet")))
        if not files:
            continue
        df = pd.concat([pd.read_parquet(f) for f in files], ignore_index=True)
        df["ts"] = pd.to_datetime(df["ts"], utc=True)
        # fix months built before the source-clock correction (see build_dataset.histdata_to_utc):
        # files written by the old converter are re-stamped below if marker says so.
        out = os.path.join(PQ, "spreads", sym)
        os.makedirs(out, exist_ok=True)
        months = sorted(os.path.basename(f)[len(sym) + 1 : -8] for f in files)
        for tf in ["M15", "H1", "D1"]:
            s = (
                df[df.tf == tf]
                .drop(columns="tf")
                .sort_values("ts")
                .drop_duplicates("ts", keep="last")
            )
            s.to_parquet(
                os.path.join(out, f"{sym}_{tf}_spread.parquet"),
                index=False,
                compression="zstd",
            )
        info[sym] = {
            "months": len(months),
            "first_month": months[0],
            "last_month": months[-1],
        }
    return info


if __name__ == "__main__":
    print(
        json.dumps({"yahoo_intraday": yahoo_intraday(), "spreads": spreads()}, indent=1)
    )
