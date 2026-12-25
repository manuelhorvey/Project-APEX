#!/usr/bin/env python3
"""Write manifest.json for the Gate 3 data set (read by apexbt.data.load_manifest).

The harness reads data/manifest.json and accepts a dict with a "files" list; each record needs
symbol, timeframe and path (relative to the data root). Records are keyed by (symbol, timeframe),
and a later duplicate key silently replaces an earlier one, so "files" holds ONLY the canonical
series. Alternates (Yahoo D1 second source, Yahoo futures intraday), spread sidecars and macro
reference series live in separate top-level lists that the loader ignores.

Also writes inventory.json: one record per Parquet file with validation results.
Run from the data root:  .venv/bin/python scripts/build_manifest.py
"""

import glob, json, os
from datetime import datetime, UTC
import pandas as pd
import pyarrow.parquet as pq

ROOT = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
os.chdir(ROOT)

TF_ORDER = {"M1": 0, "M15": 1, "H1": 2, "H4": 3, "D1": 4}


def inspect(path):
    pf = pq.ParquetFile(path)
    sch = pf.schema_arrow
    df = pf.read().to_pandas()
    rec = {
        "path": path,
        "bytes": os.path.getsize(path),
        "columns": {n: str(t) for n, t in zip(sch.names, sch.types)},
        "rows": int(len(df)),
    }
    tcol = "ts" if "ts" in df.columns else "date"
    t = df[tcol]
    rec["time_column"] = tcol
    rec["tz"] = str(t.dt.tz) if isinstance(t.dtype, pd.DatetimeTZDtype) else "naive"
    keys = ["symbol", tcol] if "symbol" in df.columns else [tcol]
    rec["duplicate_ts"] = int(df.duplicated(keys).sum())
    if "symbol" in df.columns:
        rec["monotonic"] = bool(
            all(g[tcol].is_monotonic_increasing for _, g in df.groupby("symbol"))
        )
        rec["symbols"] = sorted(df.symbol.unique().tolist())
    else:
        rec["monotonic"] = bool(t.is_monotonic_increasing)
    rec["start"] = pd.Timestamp(t.min()).isoformat()
    rec["end"] = pd.Timestamp(t.max()).isoformat()
    if {"open", "high", "low", "close"} <= set(df.columns):
        o = df[["open", "high", "low", "close"]]
        rec["nan_ohlc"] = int(o.isna().any(axis=1).sum())
        rec["nonpositive_ohlc"] = int((o <= 0).any(axis=1).sum())
        rec["high_lt_low"] = int((df.high < df.low).sum())
        rec["ohlc_envelope_violations"] = int(
            (
                (df.high < df[["open", "close"]].max(axis=1))
                | (df.low > df[["open", "close"]].min(axis=1))
            ).sum()
        )
        rec["flat_bars"] = int((df.high == df.low).sum())
        rec["has_spread_column"] = "spread" in df.columns
    return rec, df


def iso(s):
    return pd.Timestamp(s).isoformat()


def main():
    inv = {}
    for p in sorted(glob.glob("parquet/**/*.parquet", recursive=True)):
        inv[p] = inspect(p)[0]
    json.dump(
        {
            "generated_utc": datetime.now(UTC).isoformat(timespec="seconds"),
            "files": list(inv.values()),
        },
        open("inventory.json", "w"),
        indent=1,
    )

    qr = json.load(open("quality_report.json"))
    qmap = {(s["symbol"], s["tf"], s["source"]): s for s in qr["series"]}
    bi = json.load(open("build_info.json"))

    files, alternates, spreads, reference = [], [], [], []

    # ---- HistData FX / metals / oil -------------------------------------------------
    for d in sorted(glob.glob("parquet/histdata/*")):
        sym = os.path.basename(d)
        for tf in ["M1", "M15", "H1", "H4", "D1"]:
            p = f"{d}/{sym}_{tf}.parquet"
            r = inv[p]
            issues = []
            q = qmap.get((sym, tf, "histdata"))
            if q:
                if tf in ("M15", "H1", "H4"):
                    issues.append(
                        f"missing bars excl. closures: {q['missing_bars_excl_closures']} "
                        f"({q['missing_pct_of_expected']}% of expected); internal gaps: {q['internal_gaps']}"
                    )
                    if q.get("spike_bars"):
                        issues.append(
                            f"spike bars flagged (not removed): {q['spike_bars']}"
                        )
                if tf == "D1":
                    issues.append(
                        f"missing weekdays: {q.get('missing_weekdays')}; thin days (<300 M1 bars): {q.get('thin_days_lt_300_m1')}"
                    )
            if sym == "AUDJPY":
                issues.append(
                    "source gap 2011-12-30..2012-10-01 and 2012-11-01..2013-01-02 (only 24 D1 bars in 2012)"
                )
                issues.append(
                    "bad ticks 2005-05-01..2005-05-15 removed at build (14,295 M1 rows)"
                )
                if q and tf != "M1":
                    issues.append(
                        "quality_report.json predates the AUDJPY rebuild; its jump/missing counts for AUDJPY are stale"
                    )
            if sym == "USDCAD":
                issues.append("source gap 2000-06-13..2001-01-02")
            if sym == "AUDUSD":
                issues.append(
                    "sparse early history: repeated multi-week gaps Jul 2000..May 2001"
                )
            if sym == "WTI":
                issues.append(
                    "HistData gap 2023-12-01..2026-06-28 (no HistData WTI files for 2024-01..2026-05); NOT patched in the canonical file"
                )
                issues.append("gap 2017-02-17..2017-02-26")
            if sym in ("XAUUSD", "XAGUSD", "BRENT", "WTI"):
                issues.append(
                    "commodity CFD session breaks (daily ~1h break) counted partly as missing by the generic FX grid"
                )
            if tf == "M1":
                issues.append("volume column is all-NaN (HistData volume is always 0)")
            sp = None
            if tf in ("M15", "H1", "D1"):
                cand = f"parquet/spreads/{sym}/{sym}_{tf}_spread.parquet"
                if os.path.exists(cand):
                    sp = cand
            files.append(
                {
                    "symbol": sym,
                    "timeframe": tf,
                    "path": p,
                    "source": "HistData.com ASCII M1 (bid)"
                    + ("" if tf == "M1" else " resampled"),
                    "price_side": "bid",
                    "has_spread": False,
                    "spread_sidecar": sp,
                    "start": r["start"],
                    "end": r["end"],
                    "rows": r["rows"],
                    "canonical": True,
                    "bar_label": "session open 17:00 America/New_York (trading_date = session end date)"
                    if tf == "D1"
                    else "bar open time, UTC",
                    "issues": issues,
                }
            )

    # ---- Binance BTCUSD -------------------------------------------------------------
    for tf in ["M15", "H1", "H4", "D1"]:
        p = f"parquet/binance/BTCUSD/BTCUSD_{tf}.parquet"
        r = inv[p]
        q = qmap.get(("BTCUSD", tf, "binance"), {})
        issues = ["BTCUSDT spot on Binance used as BTCUSD proxy"]
        if tf in ("M15", "H1"):
            issues.append(
                "after the 2018-02-08 outage, bars from 2018-02-09 09:28:14.789 UTC are offset by 14.789 s from the grid (source artefact)"
            )
        if q.get("missing_bars_excl_closures") is not None and tf != "D1":
            issues.append(
                f"missing bars: {q['missing_bars_excl_closures']} ({q['missing_pct_of_expected']}%); exchange maintenance gaps, largest 2018-02-08..09"
            )
        files.append(
            {
                "symbol": "BTCUSD",
                "timeframe": tf,
                "path": p,
                "source": "Binance public klines BTCUSDT"
                + (" resampled from H1" if tf == "H4" else ""),
                "price_side": "last trade",
                "has_spread": False,
                "spread_sidecar": None,
                "start": r["start"],
                "end": r["end"],
                "rows": r["rows"],
                "canonical": True,
                "bar_label": "bar open time, UTC"
                + (" (UTC calendar day)" if tf == "D1" else ""),
                "issues": issues,
            }
        )

    # ---- NATGAS: only Yahoo NG=F daily exists ---------------------------------------
    p = "parquet/yahoo/NATGAS/NATGAS_D1.parquet"
    r = inv[p]
    files.append(
        {
            "symbol": "NATGAS",
            "timeframe": "D1",
            "path": p,
            "source": "Yahoo Finance NG=F (NYMEX Henry Hub continuous front-month futures)",
            "price_side": "last trade (futures)",
            "has_spread": False,
            "spread_sidecar": None,
            "start": r["start"],
            "end": r["end"],
            "rows": r["rows"],
            "canonical": True,
            "bar_label": "Yahoo daily bar timestamp (exchange session)",
            "issues": [
                "only daily data; no intraday NATGAS in the free data set",
                "continuous futures: roll jumps possible; not a spot/CFD price",
                f"OHLC envelope violations (high < max(open, close) or low > min(open, close)): {r['ohlc_envelope_violations']}",
            ],
        }
    )

    # ---- Yahoo D1 alternates --------------------------------------------------------
    for d in sorted(glob.glob("parquet/yahoo/*")):
        sym = os.path.basename(d)
        if sym == "NATGAS":
            continue
        p = f"{d}/{sym}_D1.parquet"
        r = inv[p]
        ysym = bi["yahoo"].get(sym, {}).get("yahoo_symbol")
        issues = []
        if r["ohlc_envelope_violations"]:
            issues.append(f"OHLC envelope violations: {r['ohlc_envelope_violations']}")
        if r["high_lt_low"]:
            issues.append(f"high < low rows: {r['high_lt_low']}")
        if r["nonpositive_ohlc"]:
            issues.append(
                f"non-positive prices: {r['nonpositive_ohlc']} (apexbt loader rejects these)"
            )
        if sym not in ("BTCUSD", "WTI", "BRENT", "XAUUSD", "XAGUSD"):
            issues.append(
                "contains Sunday-stamped bars; daily return correlation with HistData is weak before 2015"
            )
        if sym in ("WTI", "BRENT", "XAUUSD", "XAGUSD"):
            issues.append("futures continuous front-month proxy, not spot")
        alternates.append(
            {
                "symbol": sym,
                "timeframe": "D1",
                "path": p,
                "source": f"Yahoo Finance {ysym}",
                "price_side": "last trade",
                "has_spread": False,
                "start": r["start"],
                "end": r["end"],
                "rows": r["rows"],
                "canonical": False,
                "role": "second-source cross-check"
                + ("; longer history than canonical" if sym in ("BTCUSD",) else ""),
                "issues": issues,
            }
        )

    # ---- Yahoo intraday futures alternates (WTI gap coverage) ------------------------
    for sym in ["WTI", "BRENT"]:
        for tf in ["H1", "H4"]:
            p = f"parquet/yahoo_intraday/{sym}/{sym}_FUT_{tf}.parquet"
            if not os.path.exists(p):
                continue
            r = inv[p]
            alternates.append(
                {
                    "symbol": sym,
                    "timeframe": tf,
                    "path": p,
                    "source": f"Yahoo Finance {'CL=F' if sym == 'WTI' else 'BZ=F'} hourly continuous front-month futures",
                    "price_side": "last trade (futures)",
                    "has_spread": False,
                    "start": r["start"],
                    "end": r["end"],
                    "rows": r["rows"],
                    "canonical": False,
                    "role": (
                        "covers most of the HistData WTI gap from 2024-08-04 (gap 2023-12-01..2026-06-28 remains uncovered 2023-12-01..2024-08-04)"
                        if sym == "WTI"
                        else "cross-check / optional extension"
                    ),
                    "issues": [
                        "continuous futures, roll jumps possible",
                        "not spliced into the canonical HistData series",
                    ],
                }
            )

    # ---- spread sidecars ------------------------------------------------------------
    for d in sorted(glob.glob("parquet/spreads/*")):
        sym = os.path.basename(d)
        months = sorted(
            os.path.basename(f)[len(sym) + 1 : -8]
            for f in glob.glob(f"raw/spreads/{sym}/*.parquet")
        )
        for tf in ["M15", "H1", "D1"]:
            p = f"{d}/{sym}_{tf}_spread.parquet"
            if not os.path.exists(p):
                continue
            s = pd.read_parquet(p)
            o = pd.read_parquet(
                f"parquet/histdata/{sym}/{sym}_{tf}.parquet", columns=["ts"]
            )
            ow = o[(o.ts >= s.ts.min()) & (o.ts <= s.ts.max())]
            cov = float(ow.ts.isin(s.ts).mean()) if len(ow) else None
            mset = set(months)
            missing = []
            yy, mm = int(months[0][:4]), int(months[0][4:])
            while (yy, mm) <= (2026, 11):
                k = f"{yy}{mm:02d}"
                if k not in mset:
                    missing.append(k)
                mm += 1
                if mm == 13:
                    yy, mm = yy + 1, 1
            spreads.append(
                {
                    "missing_months_through_202611": missing,
                    "symbol": sym,
                    "timeframe": tf,
                    "path": p,
                    "source": "HistData.com tick files (ask - bid), aggregated per bar",
                    "months": len(months),
                    "first_month": months[0],
                    "last_month": months[-1],
                    "complete_2015_2026": len(months) >= 143,
                    "start": iso(s.ts.min()),
                    "end": iso(s.ts.max()),
                    "rows": int(len(s)),
                    "ohlc_bar_coverage_in_window": round(cov, 4)
                    if cov is not None
                    else None,
                    "median_spread_price_units": float(s.spread_median.median()),
                    "columns": list(s.columns),
                }
            )

    # ---- macro reference series -----------------------------------------------------
    for p in sorted(glob.glob("parquet/macro/*.parquet")):
        name = os.path.basename(p)[:-8]
        r = inv[p]
        reference.append(
            {
                "series": name,
                "path": p,
                "rows": r["rows"],
                "start": r["start"][:10],
                "end": r["end"][:10],
                "columns": list(r["columns"]),
                "time_tz": r["tz"],
                "source": (
                    "EIA"
                    if name.startswith("EIA") or name == "WTI_CURVE_EIA"
                    else "FRED"
                    if name.startswith("FRED") or name.startswith("RATE")
                    else "derived from FRED OECD 3M interbank rates"
                ),
            }
        )

    manifest = {
        "name": "Project APEX Gate 3 free historical data set",
        "generated_utc": datetime.now(UTC).isoformat(timespec="seconds"),
        "data_root": ROOT,
        "path_convention": "all 'path' values are relative to this data root",
        "timestamp_convention": "ts = bar OPEN time, tz-aware UTC. HistData D1 = 17:00->17:00 America/New_York session, ts = session start. BTC D1 = UTC day.",
        "canonical_d1_rule": "HistData D1 for the 28 FX pairs, XAUUSD, XAGUSD, BRENT, WTI (clean OHLC, same bid source and session as intraday); Binance D1 for BTCUSD; Yahoo NG=F D1 for NATGAS (only source).",
        "loader_note": "apexbt.data.load_manifest keys 'files' by (symbol, timeframe). CARRY_3M_DIFF is listed with timeframe D1 so resolve_parquet_path('CARRY_3M_DIFF','D1') finds it, but it is a monthly long table (symbol, date, base_rate, quote_rate, diff_base_minus_quote), not OHLC, and apexbt's OHLC validator rejects it.",
        "files": files,
        "alternates": alternates,
        "spread_sidecars": spreads,
        "reference_series": reference,
    }
    carry = [x for x in reference if x["series"] == "CARRY_3M_DIFF"][0]
    manifest["files"].append(
        {
            "symbol": "CARRY_3M_DIFF",
            "timeframe": "D1",
            "path": carry["path"],
            "source": "derived: FRED OECD 3-month interbank rates, base minus quote, monthly, percent p.a.",
            "price_side": "n/a (rate differential)",
            "has_spread": False,
            "start": carry["start"],
            "end": carry["end"],
            "rows": carry["rows"],
            "canonical": True,
            "kind": "monthly_long_table",
            "frequency": "monthly",
            "issues": [
                "not OHLC: columns symbol, date (naive), base_rate, quote_rate, diff_base_minus_quote",
                "timeframe label D1 is a lookup key only; observations are monthly",
                "ends 2026-01 for EUR/GBP pairs, 2026-11 otherwise",
            ],
        }
    )
    files_sorted = sorted(
        manifest["files"], key=lambda x: (x["symbol"], TF_ORDER.get(x["timeframe"], 9))
    )
    manifest["files"] = files_sorted
    with open("manifest.json", "w") as f:
        json.dump(manifest, f, indent=1)
    print(
        "files",
        len(files_sorted),
        "alternates",
        len(alternates),
        "spreads",
        len(spreads),
        "reference",
        len(reference),
    )


if __name__ == "__main__":
    main()
