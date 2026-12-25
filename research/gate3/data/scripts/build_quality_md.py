#!/usr/bin/env python3
"""Generate QUALITY.md from manifest.json, inventory.json, quality_report.json and build_info.json."""

import json, os

ROOT = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
os.chdir(ROOT)
m = json.load(open("manifest.json"))
inv = {r["path"]: r for r in json.load(open("inventory.json"))["files"]}
qr = json.load(open("quality_report.json"))
bi = json.load(open("build_info.json"))
qmap = {(s["symbol"], s["tf"]): s for s in qr["series"]}


def d(s):
    return str(s)[:10]


L = []
A = L.append
A("# Gate 3 free historical data set: quality report")
A("")
A(
    f"Generated {m['generated_utc']} from `quality_report.json`, `build_info.json`, `inventory.json` and `manifest.json`. "
    "All sources are free (HistData.com, Binance public data, Yahoo Finance chart API, EIA, FRED). Nothing was purchased."
)
A("")
A("## 1. Inventory result")
A("")
n = len(inv)
A(
    f"- {n} Parquet files opened successfully (222 from the previous run, plus 4 Yahoo futures intraday alternates built here "
    "from the already-downloaded `raw/yahoo_intraday/*.json`, plus spread sidecars built from the already-downloaded tick reductions). No file was corrupt, nothing was re-downloaded."
)
utc = sum(1 for r in inv.values() if r["tz"] == "UTC")
A(
    f"- `ts` is tz-aware UTC in all {utc} price/spread files. The {n - utc} macro reference files use a tz-naive `date` column (calendar dates)."
)
A(
    f"- Duplicate timestamps: {sum(r['duplicate_ts'] for r in inv.values())}. Non-monotonic files: {sum(1 for r in inv.values() if not r['monotonic'])}. NaN prices: {sum(r.get('nan_ohlc', 0) for r in inv.values())}."
)
A(
    "- Canonical HistData and Binance files: 0 non-positive prices, 0 high < low, 0 OHLC envelope violations."
)
bad = [
    (p, r)
    for p, r in inv.items()
    if r.get("nonpositive_ohlc")
    or r.get("high_lt_low")
    or r.get("ohlc_envelope_violations")
]
A(
    f"- Yahoo D1 alternates are weaker: {len(bad)} Yahoo files have OHLC envelope violations (high < max(open, close) or low > min(open, close)); "
    "Yahoo BRENT has 6 rows with high < low, Yahoo XAUUSD 1; Yahoo WTI CL=F has 2 non-positive rows (April 2020 negative WTI), which the apexbt loader rejects. "
    "This is one reason the Yahoo D1 files are alternates, not canonical."
)
A("- Full per-file results: `inventory.json`.")
A("")
A("## 2. Canonical series (manifest `files`)")
A("")
A(
    "`ts` is the bar open time in UTC. HistData prices are **bid**. D1 for FX/metals/oil is the 17:00-17:00 America/New_York session, "
    "stamped at the session start. BTCUSD is Binance BTCUSDT last-trade, D1 = UTC day. Spread = a sidecar file of tick-derived spreads exists (the OHLC files themselves carry no `spread` column)."
)
A("")
A(
    "| Symbol | Timeframes | Start | End | D1 rows | Source | Price side | Spread sidecar |"
)
A("|---|---|---|---|---|---|---|---|")
bysym = {}
for f in m["files"]:
    bysym.setdefault(f["symbol"], []).append(f)
for sym, fs in bysym.items():
    fs = sorted(
        fs,
        key=lambda x: (
            ["M1", "M15", "H1", "H4", "D1"].index(x["timeframe"])
            if x["timeframe"] in ["M1", "M15", "H1", "H4", "D1"]
            else 9
        ),
    )
    tfs = ", ".join(x["timeframe"] for x in fs)
    d1 = [x for x in fs if x["timeframe"] == "D1"][0]
    start = min(x["start"] for x in fs)
    end = max(x["end"] for x in fs)
    sp = (
        "yes (M15/H1/D1, from 2015)"
        if any(x.get("spread_sidecar") for x in fs)
        else "no"
    )
    if sp.startswith("yes"):
        sc = [x for x in m["spread_sidecars"] if x["symbol"] == sym]
        if sc and any(x.get("missing_months_through_202611") for x in sc):
            sp = f"partial ({sc[0]['months']} of 143 months at snapshot)"
    src = d1["source"].split(" resampled")[0]
    A(
        f"| {sym} | {tfs} | {d(start)} | {d(end)} | {d1['rows']} | {src} | {d1['price_side']} | {sp} |"
    )
A("")
A(
    "Start/end are the first/last `ts` across the symbol's timeframes. HistData ends 2026-11-13 (November 2026 monthly file); Binance and Yahoo run to 2026-12-24/25."
)
A("")
A("## 3. Canonical D1 choices")
A("")
A("| Symbol | Canonical D1 | Why | Alternate kept |")
A("|---|---|---|---|")
for sym, fs in bysym.items():
    if sym == "CARRY_3M_DIFF":
        continue
    d1 = [x for x in fs if x["timeframe"] == "D1"][0]
    alt = [a for a in m["alternates"] if a["symbol"] == sym and a["timeframe"] == "D1"]
    alts = (
        "; ".join(
            f"`{a['path']}` ({d(a['start'])}..{d(a['end'])}, {a['rows']} rows)"
            for a in alt
        )
        or "none"
    )
    if sym == "BTCUSD":
        why = "Binance exchange klines, clean OHLC, real volume, same source as M15/H1/H4. Yahoo BTC-USD starts earlier (2014-09-17) but is a composite index."
    elif sym == "NATGAS":
        why = "Only free daily source available (Yahoo NG=F continuous futures)."
    else:
        why = "HistData bid bars, clean OHLC, same source and 17:00 NY session as the intraday files."
        if alt and alt[0]["start"] < d1["start"]:
            why += (
                f" Yahoo starts earlier ({d(alt[0]['start'])}) but has envelope violations"
                + (
                    " and Sunday bars"
                    if sym not in ("WTI", "BRENT", "XAUUSD", "XAGUSD")
                    else " and is a futures proxy"
                )
                + "."
            )
    A(f"| {sym} | `{d1['path']}` ({d(d1['start'])}..{d(d1['end'])}) | {why} | {alts} |")
A("")
A(
    "Rule applied: longest **clean** history, where clean means consistent OHLC, no duplicate/Sunday bars, and the same instrument and session definition as the intraday series. "
    "Yahoo FX daily starts earlier than HistData for several crosses (e.g. AUDCAD 2003-12 vs 2007-09, EURGBP 1999-01 vs 2002-03), but Yahoo FX daily carries Sunday-stamped bars and its daily-return correlation with HistData is only about 0.25-0.56 before 2015 (about 0.99 from 2015). So HistData is canonical everywhere it exists."
)
A("")
A("## 4. Coverage, gaps and spikes (from quality_report.json)")
A("")
A(
    "Missing bars exclude weekend closures. Spike bars are isolated one-bar excursions that reverse on the next bar; they are flagged, not removed. "
    "Largest internal gaps are mostly Christmas/New Year closures that the generic closure filter did not fully exclude."
)
A("")
A(
    "| Symbol | TF | Rows | Missing bars | Missing % | Internal gaps | Spikes | Large jumps | Flat bars |"
)
A("|---|---|---|---|---|---|---|---|---|")
for s in qr["series"]:
    if s["tf"] not in ("M15", "H1", "H4"):
        continue
    A(
        f"| {s['symbol']} | {s['tf']} | {s['rows']} | {s['missing_bars_excl_closures']} | {s['missing_pct_of_expected']} | {s['internal_gaps']} | {s['spike_bars']} | {s['large_jumps']} | {s['flat_bars']} |"
    )
A("")
A("| Symbol | D1 rows | Missing weekdays | Thin days (<300 M1) |")
A("|---|---|---|---|")
for s in qr["series"]:
    if s["tf"] == "D1":
        A(
            f"| {s['symbol']} | {s['rows']} | {s.get('missing_weekdays', s.get('missing_days'))} | {s.get('thin_days_lt_300_m1', '')} |"
        )
A("")
A(
    "Caveats on this table: `quality_report.json` was written at 10:33 GMT, before the final rebuild at 10:43-10:45 GMT. "
    "Row counts still match for every series except AUDJPY (all timeframes) and AUDUSD (a few rows), which were rebuilt with bad-tick removal. "
    "AUDJPY's report entry still shows the May 2005 bad ticks (196 large jumps on H1, daily log-moves above 4); in the current files the largest AUDJPY daily move is about 12% (2008-10-28). "
    "M1 files were not covered by quality_report.json; they were validated here for schema, ordering, duplicates and price sanity (inventory.json)."
)
A("")
A("### Notable gaps")
A("")
A(
    "- **WTI**: HistData has no data from 2023-12-01 22:00 UTC to 2026-06-28 21:00 UTC (the HistData WTI downloads for 2024, 2025 and 2026-01..05 failed with no token). Also 2017-02-17..2017-02-26. See section 7."
)
A(
    "- **AUDJPY**: source gaps 2011-12-30..2012-10-01 and 2012-11-01..2013-01-02 (only 24 D1 bars in 2012); 2005-04-29..2005-05-16 after bad-tick removal."
)
A("- **USDCAD**: source gap 2000-06-13..2001-01-02.")
A(
    "- **AUDUSD**: sparse early history, repeated multi-week gaps between Jul 2000 and May 2001; 291 missing weekdays on D1, 126 thin days."
)
A(
    "- Early-2000s majors (EURUSD, GBPUSD, USDJPY, USDCHF): gaps of about 11 days in Jan 2001 and Feb 2002."
)
A(
    "- **BTCUSD**: exchange maintenance gaps, largest 2018-02-08 00:00 to 2018-02-09 ~09:28 UTC; D1 has no missing days."
)
A(
    "- Metals and oil have a daily session break; the generic FX expected-grid counts part of it, so their missing-% (3.5-9.7% on H1) overstates real gaps. Brent H1 is the highest."
)
A("")
A("## 5. Duplicates and cleaning (build_info.json)")
A("")
A(
    "| Symbol | Raw M1 rows | Duplicate source ts | Conflicting duplicates | Weekend rows dropped | Bad ticks dropped | Final M1 rows |"
)
A("|---|---|---|---|---|---|---|")
for s, i in sorted(bi["histdata"].items()):
    A(
        f"| {s} | {i['raw_rows']} | {i['duplicate_source_ts']} | {i['duplicate_conflicting']} | {i['weekend_window_rows_dropped']} | {i['bad_tick_rows_dropped']} | {i['m1_rows']} |"
    )
A("")
A(
    "Duplicates on the source clock were removed (keep last) before conversion; no duplicate UTC timestamps remain. Bad ticks were removed only for FX; "
    "for gold, silver and oil, extreme moves were kept because they can be genuine. Binance: 0 duplicates removed."
)
A("")
A("## 6. Timezone and DST handling")
A("")
A(
    "- HistData timestamps carry no zone. The previous run verified the clock empirically against 08:30 New York news spikes on EURUSD: "
    "before 2019 the source clock equals America/New_York local time; from 2019 it equals Europe/London local time minus 5 hours. "
    "The two rules agree except in the weeks when US and EU daylight-saving switch dates differ, which is where the check discriminates."
)
A(
    "- Conversion (`build_dataset.histdata_to_utc`): before 2019-01-01 localise to America/New_York; from 2019 add 5 h and localise to Europe/London; then convert to UTC. "
    "Rows landing on ambiguous or nonexistent local times are dropped; build_info records `dst_unresolved_dropped` = 0 for every symbol."
)
A(
    "- The same conversion is applied to the tick-derived spread files, so spread bars line up with OHLC bars (99.98-100% of OHLC bars in the spread window have a spread)."
)
A(
    "- D1 sessions: 17:00 to 17:00 America/New_York, so the UTC stamp is 21:00 (US summer time) or 22:00 (winter). `trading_date` is the session end date."
)
A(
    "- Binance is UTC natively (milliseconds, microseconds from 2025). Yahoo daily timestamps are kept as delivered."
)
A("")
A("## 7. WTI gap and the Yahoo patch")
A("")
A(
    "The previous run's notes say the WTI gap was patched with Yahoo CL=F hourly from Aug 2024. **The canonical WTI files on disk are not patched**: "
    "WTI M1/M15/H1/H4/D1 all jump from 2023-12-01 to 2026-06-28. The Yahoo CL=F and BZ=F hourly downloads exist in `raw/yahoo_intraday/` "
    "(2024-08-04 22:00 to 2026-12-24 18:00 UTC). They were converted here, with the existing `build_supplemental.yahoo_intraday()`, into "
    "`parquet/yahoo_intraday/{WTI,BRENT}/{SYM}_FUT_{H1,H4}.parquet` and listed as alternates."
)
A("")
A(
    "They were not spliced into the canonical series because they are continuous front-month futures (roll effects possible), and splicing would mix instruments inside one series without a flag column. "
    "Where both exist, CL=F H1 tracks HistData WTI closely (median absolute difference about 0.03%, hourly-return correlation about 0.96 over 2,250 overlapping hours). "
    "The stretch 2023-12-01..2024-08-04 is not covered by any intraday source; Yahoo CL=F **daily** (`parquet/yahoo/WTI/WTI_D1.parquet`) covers it, with the April 2020 negative-price rows noted above."
)
A("")
A("## 8. Spread coverage")
A("")
A(
    "Dukascopy rate-limited the previous run (HTTP 429), so spreads were computed from HistData tick files (bid and ask) for 2015-01..2026-11. "
    "Spread = ask - bid in price units; per bar: mean, median, min, max, close and tick count. Sidecars: `parquet/spreads/<SYM>/<SYM>_<TF>_spread.parquet`."
)
A("")
A(
    "| Symbol | TF | Months | Missing months | First | Last | Rows | Start | End | OHLC bar coverage in window | Median spread |"
)
A("|---|---|---|---|---|---|---|---|---|---|---|")
for s in m["spread_sidecars"]:
    A(
        f"| {s['symbol']} | {s['timeframe']} | {s['months']} | {len(s.get('missing_months_through_202611', []))} | {s['first_month']} | {s['last_month']} | {s['rows']} | {d(s['start'])} | {d(s['end'])} | {s['ohlc_bar_coverage_in_window']} | {s['median_spread_price_units']:.6g} |"
    )
A("")
A(
    "- The OHLC files have **no `spread` column**, so `has_spread` is false for every canonical entry and apexbt falls back to the broker profile's typical spread. "
    "To use observed spreads, join the sidecar on `ts` (for example `spread_median` or `spread_close`)."
)
A("- No spreads before 2015, none for M1/H4, and none for crosses, metals, oil or BTC.")
A(
    "- A previous-run process (`scripts/fetch_histdata_ticks_spreads.py`) was still downloading tick months while this report was written. "
    "The sidecars are a snapshot; re-run `scripts/build_supplemental.py` and then `scripts/build_manifest.py` after it finishes to pick up USDCAD and the remaining symbols."
)
A("- These are HistData's spreads, not Exness spreads.")
A("")
A("## 9. Cross-source checks (quality_report.json)")
A("")
A(
    "| Series | Compared with | Overlap | Median abs diff % | Daily return corr | 2015+ | pre-2015 |"
)
A("|---|---|---|---|---|---|---|")
for k, v in qr["cross_checks"].items():
    A(
        f"| {k} | {v.get('other')} | {v.get('overlap_start', '')}..{v.get('overlap_end', '')} | {v.get('median_abs_rel_diff_pct')} | {v.get('daily_return_corr')} | {v.get('daily_return_corr_2015plus', '')} | {v.get('daily_return_corr_pre2015', '')} |"
    )
A("")
A(
    "FX levels agree closely (median difference about 0.01-0.02%). Return correlations are high from 2015 and weak before, which points to Yahoo's pre-2015 FX daily bars (different day boundary / Sunday bars) rather than HistData errors. "
    "EURGBP stays at 0.86 even after 2015. Brent vs EIA Brent spot is loose (median difference 1.3%) because HistData BRENT is a CFD and EIA is dated-spot."
)
A("")
A("## 10. Known limitations per series")
A("")
for sym, fs in bysym.items():
    iss = []
    for f in fs:
        for i in f["issues"]:
            if i not in iss:
                iss.append(i)
    A(f"- **{sym}**: " + ("; ".join(iss) if iss else "none recorded"))
A("")
A("General limitations:")
A("")
A(
    "- HistData prices are bid only; no broker (Exness) price history is included. Broker-specific spreads, swaps and contract specs come from the broker profiles / MT5."
)
A(
    "- HistData M1 volume is always 0, stored as NaN. Only Binance BTCUSD has real volume."
)
A(
    "- Free sources end at different dates: HistData 2026-11-13, Binance 2026-12-24, Yahoo 2026-12-24/25."
)
A(
    "- CARRY_3M_DIFF is a monthly long table (28 pairs) of 3-month rate differentials, not OHLC. It is in the manifest under timeframe D1 only as a lookup key; apexbt's OHLC loader rejects it, so read it with pandas."
)
A("- EIA WTI futures curve (C1-C4) ends 2024-04-05, when EIA discontinued the series.")
A("")
A("## 11. Disk usage")
A("")
A("See README.md.")
open("QUALITY.md", "w").write("\n".join(L) + "\n")
print("QUALITY.md lines", len(L))
