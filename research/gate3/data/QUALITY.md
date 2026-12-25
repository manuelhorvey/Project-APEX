# Gate 3 free historical data set: quality report

Generated 2026-12-25T10:58:01+00:00 from `quality_report.json`, `build_info.json`, `inventory.json` and `manifest.json`. All sources are free (HistData.com, Binance public data, Yahoo Finance chart API, EIA, FRED). Nothing was purchased.

## 1. Inventory result

- 250 Parquet files opened successfully (222 from the previous run, plus 4 Yahoo futures intraday alternates built here from the already-downloaded `raw/yahoo_intraday/*.json`, plus spread sidecars built from the already-downloaded tick reductions). No file was corrupt, nothing was re-downloaded.
- `ts` is tz-aware UTC in all 226 price/spread files. The 24 macro reference files use a tz-naive `date` column (calendar dates).
- Duplicate timestamps: 0. Non-monotonic files: 0. NaN prices: 0.
- Canonical HistData and Binance files: 0 non-positive prices, 0 high < low, 0 OHLC envelope violations.
- Yahoo D1 alternates are weaker: 34 Yahoo files have OHLC envelope violations (high < max(open, close) or low > min(open, close)); Yahoo BRENT has 6 rows with high < low, Yahoo XAUUSD 1; Yahoo WTI CL=F has 2 non-positive rows (April 2020 negative WTI), which the apexbt loader rejects. This is one reason the Yahoo D1 files are alternates, not canonical.
- Full per-file results: `inventory.json`.

## 2. Canonical series (manifest `files`)

`ts` is the bar open time in UTC. HistData prices are **bid**. D1 for FX/metals/oil is the 17:00-17:00 America/New_York session, stamped at the session start. BTCUSD is Binance BTCUSDT last-trade, D1 = UTC day. Spread = a sidecar file of tick-derived spreads exists (the OHLC files themselves carry no `spread` column).

| Symbol | Timeframes | Start | End | D1 rows | Source | Price side | Spread sidecar |
|---|---|---|---|---|---|---|---|
| AUDCAD | M1, M15, H1, H4, D1 | 2007-09-30 | 2026-11-13 | 4956 | HistData.com ASCII M1 (bid) | bid | no |
| AUDCHF | M1, M15, H1, H4, D1 | 2008-03-30 | 2026-11-13 | 4841 | HistData.com ASCII M1 (bid) | bid | no |
| AUDJPY | M1, M15, H1, H4, D1 | 2002-08-19 | 2026-11-13 | 6046 | HistData.com ASCII M1 (bid) | bid | no |
| AUDNZD | M1, M15, H1, H4, D1 | 2007-09-30 | 2026-11-13 | 4959 | HistData.com ASCII M1 (bid) | bid | no |
| AUDUSD | M1, M15, H1, H4, D1 | 2000-06-04 | 2026-11-13 | 6608 | HistData.com ASCII M1 (bid) | bid | yes (M15/H1/D1, from 2015) |
| BRENT | M1, M15, H1, H4, D1 | 2010-11-14 | 2026-11-13 | 4139 | HistData.com ASCII M1 (bid) | bid | no |
| BTCUSD | M15, H1, H4, D1 | 2017-08-17 | 2026-12-24 | 3417 | Binance public klines BTCUSDT | last trade | no |
| CADCHF | M1, M15, H1, H4, D1 | 2008-03-30 | 2026-11-13 | 4842 | HistData.com ASCII M1 (bid) | bid | no |
| CADJPY | M1, M15, H1, H4, D1 | 2007-03-18 | 2026-11-13 | 5110 | HistData.com ASCII M1 (bid) | bid | no |
| CARRY_3M_DIFF | D1 | 1957-01-01 | 2026-11-01 | 12888 | derived: FRED OECD 3-month interbank rates, base minus quote, monthly, percent p.a. | n/a (rate differential) | no |
| CHFJPY | M1, M15, H1, H4, D1 | 2002-08-19 | 2026-11-13 | 6293 | HistData.com ASCII M1 (bid) | bid | no |
| EURAUD | M1, M15, H1, H4, D1 | 2002-08-19 | 2026-11-13 | 6286 | HistData.com ASCII M1 (bid) | bid | no |
| EURCAD | M1, M15, H1, H4, D1 | 2007-03-18 | 2026-11-13 | 5110 | HistData.com ASCII M1 (bid) | bid | no |
| EURCHF | M1, M15, H1, H4, D1 | 2002-01-13 | 2026-11-13 | 6391 | HistData.com ASCII M1 (bid) | bid | no |
| EURGBP | M1, M15, H1, H4, D1 | 2002-03-03 | 2026-11-13 | 6395 | HistData.com ASCII M1 (bid) | bid | no |
| EURJPY | M1, M15, H1, H4, D1 | 2002-03-03 | 2026-11-13 | 6396 | HistData.com ASCII M1 (bid) | bid | no |
| EURNZD | M1, M15, H1, H4, D1 | 2008-03-30 | 2026-11-13 | 4840 | HistData.com ASCII M1 (bid) | bid | no |
| EURUSD | M1, M15, H1, H4, D1 | 2000-05-30 | 2026-11-13 | 6814 | HistData.com ASCII M1 (bid) | bid | yes (M15/H1/D1, from 2015) |
| GBPAUD | M1, M15, H1, H4, D1 | 2007-09-30 | 2026-11-13 | 4957 | HistData.com ASCII M1 (bid) | bid | no |
| GBPCAD | M1, M15, H1, H4, D1 | 2007-09-30 | 2026-11-13 | 4956 | HistData.com ASCII M1 (bid) | bid | no |
| GBPCHF | M1, M15, H1, H4, D1 | 2002-08-19 | 2026-11-13 | 6283 | HistData.com ASCII M1 (bid) | bid | no |
| GBPJPY | M1, M15, H1, H4, D1 | 2002-04-30 | 2026-11-13 | 6354 | HistData.com ASCII M1 (bid) | bid | no |
| GBPNZD | M1, M15, H1, H4, D1 | 2008-03-30 | 2026-11-13 | 4839 | HistData.com ASCII M1 (bid) | bid | no |
| GBPUSD | M1, M15, H1, H4, D1 | 2000-05-30 | 2026-11-13 | 6815 | HistData.com ASCII M1 (bid) | bid | yes (M15/H1/D1, from 2015) |
| NATGAS | D1 | 2000-08-30 | 2026-12-24 | 6611 | Yahoo Finance NG=F (NYMEX Henry Hub continuous front-month futures) | last trade (futures) | no |
| NZDCAD | M1, M15, H1, H4, D1 | 2008-03-30 | 2026-11-13 | 4841 | HistData.com ASCII M1 (bid) | bid | no |
| NZDCHF | M1, M15, H1, H4, D1 | 2008-03-30 | 2026-11-13 | 4841 | HistData.com ASCII M1 (bid) | bid | no |
| NZDJPY | M1, M15, H1, H4, D1 | 2006-09-03 | 2026-11-13 | 5248 | HistData.com ASCII M1 (bid) | bid | no |
| NZDUSD | M1, M15, H1, H4, D1 | 2005-08-14 | 2026-11-13 | 5520 | HistData.com ASCII M1 (bid) | bid | yes (M15/H1/D1, from 2015) |
| USDCAD | M1, M15, H1, H4, D1 | 2000-06-11 | 2026-11-13 | 6667 | HistData.com ASCII M1 (bid) | bid | yes (M15/H1/D1, from 2015) |
| USDCHF | M1, M15, H1, H4, D1 | 2000-05-30 | 2026-11-13 | 6807 | HistData.com ASCII M1 (bid) | bid | yes (M15/H1/D1, from 2015) |
| USDJPY | M1, M15, H1, H4, D1 | 2000-05-30 | 2026-11-13 | 6817 | HistData.com ASCII M1 (bid) | bid | yes (M15/H1/D1, from 2015) |
| WTI | M1, M15, H1, H4, D1 | 2010-11-14 | 2026-11-13 | 3470 | HistData.com ASCII M1 (bid) | bid | no |
| XAGUSD | M1, M15, H1, H4, D1 | 2009-05-03 | 2026-11-13 | 4534 | HistData.com ASCII M1 (bid) | bid | no |
| XAUUSD | M1, M15, H1, H4, D1 | 2009-03-15 | 2026-11-13 | 4568 | HistData.com ASCII M1 (bid) | bid | partial (77 of 143 months at snapshot) |

Start/end are the first/last `ts` across the symbol's timeframes. HistData ends 2026-11-13 (November 2026 monthly file); Binance and Yahoo run to 2026-12-24/25.

## 3. Canonical D1 choices

| Symbol | Canonical D1 | Why | Alternate kept |
|---|---|---|---|
| AUDCAD | `parquet/histdata/AUDCAD/AUDCAD_D1.parquet` (2007-09-30..2026-11-12) | HistData bid bars, clean OHLC, same source and 17:00 NY session as the intraday files. Yahoo starts earlier (2003-12-01) but has envelope violations and Sunday bars. | `parquet/yahoo/AUDCAD/AUDCAD_D1.parquet` (2003-12-01..2026-12-25, 6006 rows) |
| AUDCHF | `parquet/histdata/AUDCHF/AUDCHF_D1.parquet` (2008-03-30..2026-11-12) | HistData bid bars, clean OHLC, same source and 17:00 NY session as the intraday files. Yahoo starts earlier (2003-12-01) but has envelope violations and Sunday bars. | `parquet/yahoo/AUDCHF/AUDCHF_D1.parquet` (2003-12-01..2026-12-25, 5977 rows) |
| AUDJPY | `parquet/histdata/AUDJPY/AUDJPY_D1.parquet` (2002-08-19..2026-11-12) | HistData bid bars, clean OHLC, same source and 17:00 NY session as the intraday files. | `parquet/yahoo/AUDJPY/AUDJPY_D1.parquet` (2003-12-01..2026-12-25, 6005 rows) |
| AUDNZD | `parquet/histdata/AUDNZD/AUDNZD_D1.parquet` (2007-09-30..2026-11-12) | HistData bid bars, clean OHLC, same source and 17:00 NY session as the intraday files. Yahoo starts earlier (2003-12-01) but has envelope violations and Sunday bars. | `parquet/yahoo/AUDNZD/AUDNZD_D1.parquet` (2003-12-01..2026-12-25, 6005 rows) |
| AUDUSD | `parquet/histdata/AUDUSD/AUDUSD_D1.parquet` (2000-06-04..2026-11-12) | HistData bid bars, clean OHLC, same source and 17:00 NY session as the intraday files. | `parquet/yahoo/AUDUSD/AUDUSD_D1.parquet` (2006-05-15..2026-12-25, 5362 rows) |
| BRENT | `parquet/histdata/BRENT/BRENT_D1.parquet` (2010-11-14..2026-11-12) | HistData bid bars, clean OHLC, same source and 17:00 NY session as the intraday files. Yahoo starts earlier (2007-07-30) but has envelope violations and is a futures proxy. | `parquet/yahoo/BRENT/BRENT_D1.parquet` (2007-07-30..2026-12-24, 4832 rows) |
| BTCUSD | `parquet/binance/BTCUSD/BTCUSD_D1.parquet` (2017-08-17..2026-12-24) | Binance exchange klines, clean OHLC, real volume, same source as M15/H1/H4. Yahoo BTC-USD starts earlier (2014-09-17) but is a composite index. | `parquet/yahoo/BTCUSD/BTCUSD_D1.parquet` (2014-09-17..2026-12-25, 4483 rows) |
| CADCHF | `parquet/histdata/CADCHF/CADCHF_D1.parquet` (2008-03-30..2026-11-12) | HistData bid bars, clean OHLC, same source and 17:00 NY session as the intraday files. Yahoo starts earlier (2003-12-01) but has envelope violations and Sunday bars. | `parquet/yahoo/CADCHF/CADCHF_D1.parquet` (2003-12-01..2026-12-25, 6002 rows) |
| CADJPY | `parquet/histdata/CADJPY/CADJPY_D1.parquet` (2007-03-18..2026-11-12) | HistData bid bars, clean OHLC, same source and 17:00 NY session as the intraday files. Yahoo starts earlier (2004-08-19) but has envelope violations and Sunday bars. | `parquet/yahoo/CADJPY/CADJPY_D1.parquet` (2004-08-19..2026-12-25, 5815 rows) |
| CHFJPY | `parquet/histdata/CHFJPY/CHFJPY_D1.parquet` (2002-08-19..2026-11-12) | HistData bid bars, clean OHLC, same source and 17:00 NY session as the intraday files. | `parquet/yahoo/CHFJPY/CHFJPY_D1.parquet` (2003-12-01..2026-12-25, 6004 rows) |
| EURAUD | `parquet/histdata/EURAUD/EURAUD_D1.parquet` (2002-08-19..2026-11-12) | HistData bid bars, clean OHLC, same source and 17:00 NY session as the intraday files. | `parquet/yahoo/EURAUD/EURAUD_D1.parquet` (2003-12-01..2026-12-25, 6003 rows) |
| EURCAD | `parquet/histdata/EURCAD/EURCAD_D1.parquet` (2007-03-18..2026-11-12) | HistData bid bars, clean OHLC, same source and 17:00 NY session as the intraday files. Yahoo starts earlier (2003-12-01) but has envelope violations and Sunday bars. | `parquet/yahoo/EURCAD/EURCAD_D1.parquet` (2003-12-01..2026-12-25, 5989 rows) |
| EURCHF | `parquet/histdata/EURCHF/EURCHF_D1.parquet` (2002-01-13..2026-11-12) | HistData bid bars, clean OHLC, same source and 17:00 NY session as the intraday files. | `parquet/yahoo/EURCHF/EURCHF_D1.parquet` (2003-01-23..2026-12-25, 6209 rows) |
| EURGBP | `parquet/histdata/EURGBP/EURGBP_D1.parquet` (2002-03-03..2026-11-12) | HistData bid bars, clean OHLC, same source and 17:00 NY session as the intraday files. Yahoo starts earlier (1999-01-04) but has envelope violations and Sunday bars. | `parquet/yahoo/EURGBP/EURGBP_D1.parquet` (1999-01-04..2026-12-25, 7286 rows) |
| EURJPY | `parquet/histdata/EURJPY/EURJPY_D1.parquet` (2002-03-03..2026-11-12) | HistData bid bars, clean OHLC, same source and 17:00 NY session as the intraday files. | `parquet/yahoo/EURJPY/EURJPY_D1.parquet` (2003-01-23..2026-12-25, 6211 rows) |
| EURNZD | `parquet/histdata/EURNZD/EURNZD_D1.parquet` (2008-03-30..2026-11-12) | HistData bid bars, clean OHLC, same source and 17:00 NY session as the intraday files. Yahoo starts earlier (2003-12-01) but has envelope violations and Sunday bars. | `parquet/yahoo/EURNZD/EURNZD_D1.parquet` (2003-12-01..2026-12-25, 6003 rows) |
| EURUSD | `parquet/histdata/EURUSD/EURUSD_D1.parquet` (2000-05-30..2026-11-12) | HistData bid bars, clean OHLC, same source and 17:00 NY session as the intraday files. | `parquet/yahoo/EURUSD/EURUSD_D1.parquet` (2003-12-01..2026-12-25, 5986 rows) |
| GBPAUD | `parquet/histdata/GBPAUD/GBPAUD_D1.parquet` (2007-09-30..2026-11-12) | HistData bid bars, clean OHLC, same source and 17:00 NY session as the intraday files. Yahoo starts earlier (2003-06-02) but has envelope violations and Sunday bars. | `parquet/yahoo/GBPAUD/GBPAUD_D1.parquet` (2003-06-02..2026-12-25, 6132 rows) |
| GBPCAD | `parquet/histdata/GBPCAD/GBPCAD_D1.parquet` (2007-09-30..2026-11-12) | HistData bid bars, clean OHLC, same source and 17:00 NY session as the intraday files. Yahoo starts earlier (2003-12-01) but has envelope violations and Sunday bars. | `parquet/yahoo/GBPCAD/GBPCAD_D1.parquet` (2003-12-01..2026-12-25, 6003 rows) |
| GBPCHF | `parquet/histdata/GBPCHF/GBPCHF_D1.parquet` (2002-08-19..2026-11-12) | HistData bid bars, clean OHLC, same source and 17:00 NY session as the intraday files. | `parquet/yahoo/GBPCHF/GBPCHF_D1.parquet` (2003-09-30..2026-12-25, 6044 rows) |
| GBPJPY | `parquet/histdata/GBPJPY/GBPJPY_D1.parquet` (2002-04-30..2026-11-12) | HistData bid bars, clean OHLC, same source and 17:00 NY session as the intraday files. | `parquet/yahoo/GBPJPY/GBPJPY_D1.parquet` (2003-12-01..2026-12-25, 6002 rows) |
| GBPNZD | `parquet/histdata/GBPNZD/GBPNZD_D1.parquet` (2008-03-30..2026-11-12) | HistData bid bars, clean OHLC, same source and 17:00 NY session as the intraday files. Yahoo starts earlier (2003-06-02) but has envelope violations and Sunday bars. | `parquet/yahoo/GBPNZD/GBPNZD_D1.parquet` (2003-06-02..2026-12-25, 6131 rows) |
| GBPUSD | `parquet/histdata/GBPUSD/GBPUSD_D1.parquet` (2000-05-30..2026-11-12) | HistData bid bars, clean OHLC, same source and 17:00 NY session as the intraday files. | `parquet/yahoo/GBPUSD/GBPUSD_D1.parquet` (2003-12-01..2026-12-25, 5998 rows) |
| NATGAS | `parquet/yahoo/NATGAS/NATGAS_D1.parquet` (2000-08-30..2026-12-24) | Only free daily source available (Yahoo NG=F continuous futures). | none |
| NZDCAD | `parquet/histdata/NZDCAD/NZDCAD_D1.parquet` (2008-03-30..2026-11-12) | HistData bid bars, clean OHLC, same source and 17:00 NY session as the intraday files. Yahoo starts earlier (2003-12-01) but has envelope violations and Sunday bars. | `parquet/yahoo/NZDCAD/NZDCAD_D1.parquet` (2003-12-01..2026-12-25, 6002 rows) |
| NZDCHF | `parquet/histdata/NZDCHF/NZDCHF_D1.parquet` (2008-03-30..2026-11-12) | HistData bid bars, clean OHLC, same source and 17:00 NY session as the intraday files. Yahoo starts earlier (2003-12-01) but has envelope violations and Sunday bars. | `parquet/yahoo/NZDCHF/NZDCHF_D1.parquet` (2003-12-01..2026-12-25, 5975 rows) |
| NZDJPY | `parquet/histdata/NZDJPY/NZDJPY_D1.parquet` (2006-09-03..2026-11-12) | HistData bid bars, clean OHLC, same source and 17:00 NY session as the intraday files. Yahoo starts earlier (2003-12-01) but has envelope violations and Sunday bars. | `parquet/yahoo/NZDJPY/NZDJPY_D1.parquet` (2003-12-01..2026-12-25, 6002 rows) |
| NZDUSD | `parquet/histdata/NZDUSD/NZDUSD_D1.parquet` (2005-08-14..2026-11-12) | HistData bid bars, clean OHLC, same source and 17:00 NY session as the intraday files. Yahoo starts earlier (2003-12-01) but has envelope violations and Sunday bars. | `parquet/yahoo/NZDUSD/NZDUSD_D1.parquet` (2003-12-01..2026-12-25, 5987 rows) |
| USDCAD | `parquet/histdata/USDCAD/USDCAD_D1.parquet` (2000-06-11..2026-11-12) | HistData bid bars, clean OHLC, same source and 17:00 NY session as the intraday files. | `parquet/yahoo/USDCAD/USDCAD_D1.parquet` (2003-09-16..2026-12-25, 6054 rows) |
| USDCHF | `parquet/histdata/USDCHF/USDCHF_D1.parquet` (2000-05-30..2026-11-12) | HistData bid bars, clean OHLC, same source and 17:00 NY session as the intraday files. | `parquet/yahoo/USDCHF/USDCHF_D1.parquet` (2003-09-16..2026-12-25, 6052 rows) |
| USDJPY | `parquet/histdata/USDJPY/USDJPY_D1.parquet` (2000-05-30..2026-11-12) | HistData bid bars, clean OHLC, same source and 17:00 NY session as the intraday files. Yahoo starts earlier (1996-10-30) but has envelope violations and Sunday bars. | `parquet/yahoo/USDJPY/USDJPY_D1.parquet` (1996-10-30..2026-12-25, 7820 rows) |
| WTI | `parquet/histdata/WTI/WTI_D1.parquet` (2010-11-14..2026-11-12) | HistData bid bars, clean OHLC, same source and 17:00 NY session as the intraday files. Yahoo starts earlier (2000-08-23) but has envelope violations and is a futures proxy. | `parquet/yahoo/WTI/WTI_D1.parquet` (2000-08-23..2026-12-24, 6614 rows) |
| XAGUSD | `parquet/histdata/XAGUSD/XAGUSD_D1.parquet` (2009-05-03..2026-11-12) | HistData bid bars, clean OHLC, same source and 17:00 NY session as the intraday files. Yahoo starts earlier (2000-08-30) but has envelope violations and is a futures proxy. | `parquet/yahoo/XAGUSD/XAGUSD_D1.parquet` (2000-08-30..2026-12-24, 6607 rows) |
| XAUUSD | `parquet/histdata/XAUUSD/XAUUSD_D1.parquet` (2009-03-15..2026-11-12) | HistData bid bars, clean OHLC, same source and 17:00 NY session as the intraday files. Yahoo starts earlier (2000-08-30) but has envelope violations and is a futures proxy. | `parquet/yahoo/XAUUSD/XAUUSD_D1.parquet` (2000-08-30..2026-12-24, 6606 rows) |

Rule applied: longest **clean** history, where clean means consistent OHLC, no duplicate/Sunday bars, and the same instrument and session definition as the intraday series. Yahoo FX daily starts earlier than HistData for several crosses (e.g. AUDCAD 2003-12 vs 2007-09, EURGBP 1999-01 vs 2002-03), but Yahoo FX daily carries Sunday-stamped bars and its daily-return correlation with HistData is only about 0.25-0.56 before 2015 (about 0.99 from 2015). So HistData is canonical everywhere it exists.

## 4. Coverage, gaps and spikes (from quality_report.json)

Missing bars exclude weekend closures. Spike bars are isolated one-bar excursions that reverse on the next bar; they are flagged, not removed. Largest internal gaps are mostly Christmas/New Year closures that the generic closure filter did not fully exclude.

| Symbol | TF | Rows | Missing bars | Missing % | Internal gaps | Spikes | Large jumps | Flat bars |
|---|---|---|---|---|---|---|---|---|
| AUDCAD | M15 | 470657 | 2947 | 0.622 | 118 | 8 | 1 | 27 |
| AUDCAD | H1 | 117692 | 1327 | 1.115 | 715 | 1 | 0 | 7 |
| AUDCAD | H4 | 30638 | 113 | 0.367 | 24 | 1 | 0 | 4 |
| AUDCHF | M15 | 459883 | 3090 | 0.667 | 138 | 11 | 1 | 26 |
| AUDCHF | H1 | 114997 | 1325 | 1.139 | 699 | 4 | 1 | 5 |
| AUDCHF | H4 | 29940 | 113 | 0.376 | 25 | 1 | 0 | 3 |
| AUDJPY | M15 | 574357 | 3681 | 0.637 | 133 | 15 | 235 | 148 |
| AUDJPY | H1 | 143887 | 1533 | 1.054 | 769 | 2 | 196 | 15 |
| AUDJPY | H4 | 37422 | 148 | 0.394 | 39 | 4 | 51 | 4 |
| AUDNZD | M15 | 470888 | 3259 | 0.687 | 132 | 20 | 0 | 76 |
| AUDNZD | H1 | 117757 | 1376 | 1.155 | 703 | 2 | 0 | 11 |
| AUDNZD | H4 | 30655 | 124 | 0.403 | 25 | 2 | 0 | 3 |
| AUDUSD | M15 | 616971 | 9094 | 1.453 | 232 | 21 | 2 | 1430 |
| AUDUSD | H1 | 154819 | 2789 | 1.77 | 817 | 12 | 2 | 67 |
| AUDUSD | H4 | 40335 | 411 | 1.009 | 93 | 5 | 2 | 25 |
| BRENT | M15 | 349857 | 36820 | 9.522 | 3365 | 5 | 0 | 913 |
| BRENT | H1 | 87745 | 9446 | 9.719 | 3792 | 2 | 0 | 97 |
| BRENT | H4 | 24775 | 225 | 0.9 | 129 | 2 | 0 | 1 |
| CADCHF | M15 | 459890 | 2934 | 0.634 | 120 | 8 | 2 | 50 |
| CADCHF | H1 | 115004 | 1315 | 1.131 | 709 | 2 | 1 | 7 |
| CADCHF | H4 | 29938 | 112 | 0.373 | 24 | 0 | 1 | 3 |
| CADJPY | M15 | 485881 | 2852 | 0.584 | 113 | 18 | 0 | 17 |
| CADJPY | H1 | 121485 | 1316 | 1.072 | 721 | 4 | 0 | 4 |
| CADJPY | H4 | 31615 | 110 | 0.347 | 23 | 1 | 0 | 1 |
| CHFJPY | M15 | 596769 | 4116 | 0.685 | 149 | 19 | 1 | 198 |
| CHFJPY | H1 | 149559 | 1606 | 1.062 | 759 | 7 | 1 | 26 |
| CHFJPY | H4 | 38897 | 162 | 0.415 | 44 | 4 | 1 | 9 |
| EURAUD | M15 | 595733 | 4546 | 0.757 | 183 | 7 | 0 | 142 |
| EURAUD | H1 | 149270 | 1660 | 1.1 | 746 | 3 | 0 | 31 |
| EURAUD | H4 | 38824 | 172 | 0.441 | 47 | 2 | 0 | 15 |
| EURCAD | M15 | 485875 | 2929 | 0.599 | 125 | 7 | 0 | 35 |
| EURCAD | H1 | 121493 | 1302 | 1.06 | 702 | 0 | 0 | 7 |
| EURCAD | H4 | 31614 | 109 | 0.344 | 22 | 0 | 0 | 2 |
| EURCHF | M15 | 603309 | 4293 | 0.707 | 170 | 50 | 10 | 1613 |
| EURCHF | H1 | 151491 | 1626 | 1.062 | 759 | 25 | 15 | 43 |
| EURCHF | H4 | 39400 | 161 | 0.407 | 42 | 9 | 7 | 11 |
| EURGBP | M15 | 604978 | 4003 | 0.657 | 143 | 20 | 2 | 668 |
| EURGBP | H1 | 151647 | 1577 | 1.029 | 743 | 7 | 2 | 25 |
| EURGBP | H4 | 39424 | 159 | 0.402 | 41 | 3 | 0 | 8 |
| EURJPY | M15 | 605585 | 4200 | 0.689 | 154 | 25 | 0 | 147 |
| EURJPY | H1 | 151643 | 1613 | 1.052 | 742 | 9 | 0 | 19 |
| EURJPY | H4 | 39427 | 167 | 0.422 | 44 | 5 | 0 | 6 |
| EURNZD | M15 | 459485 | 3003 | 0.649 | 118 | 10 | 1 | 66 |
| EURNZD | H1 | 114968 | 1345 | 1.156 | 724 | 2 | 0 | 7 |
| EURNZD | H4 | 29933 | 114 | 0.379 | 23 | 2 | 0 | 3 |
| EURUSD | M15 | 642079 | 4916 | 0.76 | 171 | 41 | 0 | 740 |
| EURUSD | H1 | 160954 | 1806 | 1.11 | 786 | 9 | 0 | 49 |
| EURUSD | H4 | 41879 | 194 | 0.461 | 57 | 1 | 0 | 16 |
| GBPAUD | M15 | 470612 | 3298 | 0.696 | 121 | 5 | 0 | 53 |
| GBPAUD | H1 | 117719 | 1408 | 1.182 | 718 | 1 | 0 | 7 |
| GBPAUD | H4 | 30648 | 131 | 0.426 | 26 | 1 | 0 | 4 |
| GBPCAD | M15 | 470430 | 3217 | 0.679 | 122 | 5 | 0 | 53 |
| GBPCAD | H1 | 117673 | 1395 | 1.172 | 724 | 1 | 0 | 8 |
| GBPCAD | H4 | 30636 | 127 | 0.413 | 26 | 0 | 0 | 2 |
| GBPCHF | M15 | 595500 | 4328 | 0.722 | 164 | 7 | 5 | 156 |
| GBPCHF | H1 | 149231 | 1649 | 1.093 | 770 | 3 | 3 | 32 |
| GBPCHF | H4 | 38818 | 165 | 0.423 | 48 | 2 | 3 | 11 |
| GBPJPY | M15 | 601716 | 4177 | 0.689 | 159 | 11 | 0 | 115 |
| GBPJPY | H1 | 150743 | 1607 | 1.055 | 746 | 6 | 0 | 16 |
| GBPJPY | H4 | 39204 | 160 | 0.406 | 42 | 1 | 0 | 7 |
| GBPNZD | M15 | 458841 | 3225 | 0.698 | 126 | 7 | 0 | 87 |
| GBPNZD | H1 | 114876 | 1393 | 1.198 | 728 | 2 | 0 | 13 |
| GBPNZD | H4 | 29919 | 125 | 0.416 | 27 | 2 | 0 | 3 |
| GBPUSD | M15 | 641452 | 5027 | 0.778 | 185 | 53 | 2 | 1345 |
| GBPUSD | H1 | 160955 | 1825 | 1.121 | 791 | 6 | 0 | 63 |
| GBPUSD | H4 | 41881 | 193 | 0.459 | 57 | 1 | 0 | 23 |
| NZDCAD | M15 | 459854 | 2869 | 0.62 | 112 | 8 | 0 | 54 |
| NZDCAD | H1 | 115000 | 1314 | 1.13 | 717 | 2 | 0 | 7 |
| NZDCAD | H4 | 29936 | 112 | 0.373 | 23 | 2 | 0 | 3 |
| NZDCHF | M15 | 459866 | 3021 | 0.653 | 130 | 35 | 1 | 38 |
| NZDCHF | H1 | 114998 | 1325 | 1.139 | 707 | 8 | 1 | 7 |
| NZDCHF | H4 | 29939 | 113 | 0.376 | 24 | 2 | 0 | 3 |
| NZDJPY | M15 | 498710 | 3322 | 0.662 | 143 | 23 | 1 | 45 |
| NZDJPY | H1 | 124716 | 1380 | 1.094 | 700 | 3 | 0 | 5 |
| NZDJPY | H4 | 32455 | 123 | 0.378 | 25 | 2 | 0 | 2 |
| NZDUSD | M15 | 524604 | 3018 | 0.572 | 129 | 11 | 0 | 470 |
| NZDUSD | H1 | 131273 | 1322 | 0.997 | 703 | 3 | 0 | 6 |
| NZDUSD | H4 | 34141 | 113 | 0.33 | 25 | 3 | 0 | 2 |
| USDCAD | M15 | 623319 | 5042 | 0.802 | 197 | 69 | 0 | 5028 |
| USDCAD | H1 | 157455 | 1831 | 1.15 | 811 | 19 | 0 | 186 |
| USDCAD | H4 | 40975 | 192 | 0.466 | 55 | 0 | 0 | 24 |
| USDCHF | M15 | 641344 | 5007 | 0.775 | 178 | 65 | 2 | 624 |
| USDCHF | H1 | 160776 | 1812 | 1.114 | 779 | 12 | 1 | 47 |
| USDCHF | H4 | 41838 | 194 | 0.462 | 56 | 7 | 1 | 16 |
| USDJPY | M15 | 642465 | 4889 | 0.755 | 164 | 94 | 2 | 481 |
| USDJPY | H1 | 161032 | 1815 | 1.115 | 794 | 12 | 0 | 46 |
| USDJPY | H4 | 41894 | 196 | 0.466 | 58 | 5 | 0 | 17 |
| WTI | M15 | 312949 | 6314 | 1.978 | 470 | 11 | 1 | 925 |
| WTI | H1 | 79081 | 3338 | 4.05 | 2323 | 1 | 0 | 242 |
| WTI | H4 | 21357 | 76 | 0.355 | 18 | 0 | 0 | 1 |
| XAGUSD | M15 | 413223 | 5051 | 1.208 | 269 | 20 | 0 | 989 |
| XAGUSD | H1 | 104214 | 3822 | 3.538 | 2884 | 4 | 0 | 315 |
| XAGUSD | H4 | 28039 | 101 | 0.359 | 21 | 2 | 0 | 3 |
| XAUUSD | M15 | 416915 | 4582 | 1.087 | 236 | 11 | 1 | 788 |
| XAUUSD | H1 | 105094 | 3761 | 3.455 | 2900 | 2 | 0 | 273 |
| XAUUSD | H4 | 28254 | 98 | 0.346 | 20 | 0 | 0 | 4 |
| BTCUSD | M15 | 327454 | 562 | 0.171 | 31 | 32 | 1 | 147 |
| BTCUSD | H1 | 81877 | 127 | 0.155 | 28 | 12 | 0 | 4 |
| BTCUSD | H4 | 20484 | 17 | 0.083 | 9 | 3 | 0 | 0 |

| Symbol | D1 rows | Missing weekdays | Thin days (<300 M1) |
|---|---|---|---|
| AUDCAD | 4956 | 34 | 9 |
| AUDCHF | 4841 | 19 | 8 |
| AUDJPY | 6056 | 268 | 5 |
| AUDNZD | 4959 | 31 | 11 |
| AUDUSD | 6609 | 291 | 126 |
| BRENT | 4139 | 36 | 11 |
| CADCHF | 4842 | 18 | 9 |
| CADJPY | 5110 | 20 | 4 |
| CHFJPY | 6293 | 31 | 4 |
| EURAUD | 6286 | 38 | 9 |
| EURCAD | 5110 | 20 | 7 |
| EURCHF | 6391 | 89 | 28 |
| EURGBP | 6395 | 50 | 23 |
| EURJPY | 6396 | 49 | 15 |
| EURNZD | 4840 | 20 | 11 |
| EURUSD | 6814 | 89 | 46 |
| GBPAUD | 4957 | 33 | 11 |
| GBPCAD | 4956 | 34 | 12 |
| GBPCHF | 6283 | 41 | 6 |
| GBPJPY | 6354 | 49 | 15 |
| GBPNZD | 4839 | 21 | 11 |
| GBPUSD | 6815 | 88 | 54 |
| NZDCAD | 4841 | 19 | 9 |
| NZDCHF | 4841 | 19 | 8 |
| NZDJPY | 5248 | 22 | 8 |
| NZDUSD | 5520 | 25 | 10 |
| USDCAD | 6667 | 228 | 72 |
| USDCHF | 6807 | 96 | 43 |
| USDJPY | 6817 | 86 | 31 |
| WTI | 3470 | 705 | 7 |
| XAGUSD | 4534 | 41 | 9 |
| XAUUSD | 4568 | 42 | 8 |
| BTCUSD | 3417 | 0 |  |

Caveats on this table: `quality_report.json` was written at 10:33 GMT, before the final rebuild at 10:43-10:45 GMT. Row counts still match for every series except AUDJPY (all timeframes) and AUDUSD (a few rows), which were rebuilt with bad-tick removal. AUDJPY's report entry still shows the May 2005 bad ticks (196 large jumps on H1, daily log-moves above 4); in the current files the largest AUDJPY daily move is about 12% (2008-10-28). M1 files were not covered by quality_report.json; they were validated here for schema, ordering, duplicates and price sanity (inventory.json).

### Notable gaps

- **WTI**: HistData has no data from 2023-12-01 22:00 UTC to 2026-06-28 21:00 UTC (the HistData WTI downloads for 2024, 2025 and 2026-01..05 failed with no token). Also 2017-02-17..2017-02-26. See section 7.
- **AUDJPY**: source gaps 2011-12-30..2012-10-01 and 2012-11-01..2013-01-02 (only 24 D1 bars in 2012); 2005-04-29..2005-05-16 after bad-tick removal.
- **USDCAD**: source gap 2000-06-13..2001-01-02.
- **AUDUSD**: sparse early history, repeated multi-week gaps between Jul 2000 and May 2001; 291 missing weekdays on D1, 126 thin days.
- Early-2000s majors (EURUSD, GBPUSD, USDJPY, USDCHF): gaps of about 11 days in Jan 2001 and Feb 2002.
- **BTCUSD**: exchange maintenance gaps, largest 2018-02-08 00:00 to 2018-02-09 ~09:28 UTC; D1 has no missing days.
- Metals and oil have a daily session break; the generic FX expected-grid counts part of it, so their missing-% (3.5-9.7% on H1) overstates real gaps. Brent H1 is the highest.

## 5. Duplicates and cleaning (build_info.json)

| Symbol | Raw M1 rows | Duplicate source ts | Conflicting duplicates | Weekend rows dropped | Bad ticks dropped | Final M1 rows |
|---|---|---|---|---|---|---|
| AUDCAD | 6983090 | 466 | 44 | 16 | 0 | 6982608 |
| AUDCHF | 6849105 | 428 | 6 | 17 | 0 | 6848660 |
| AUDJPY | 8392450 | 531 | 103 | 757 | 14295 | 8376867 |
| AUDNZD | 6997418 | 472 | 49 | 10 | 0 | 6996936 |
| AUDUSD | 8403731 | 432 | 12 | 810 | 5 | 8402484 |
| BRENT | 4852190 | 448 | 32 | 4 | 0 | 4851738 |
| CADCHF | 6801543 | 421 | 2 | 21 | 0 | 6801101 |
| CADJPY | 7205064 | 476 | 49 | 23 | 0 | 7204565 |
| CHFJPY | 8734924 | 882 | 431 | 742 | 4 | 8733296 |
| EURAUD | 8794093 | 476 | 54 | 764 | 1 | 8792852 |
| EURCAD | 7212368 | 508 | 81 | 29 | 0 | 7211831 |
| EURCHF | 8248076 | 428 | 8 | 1250 | 1 | 8246397 |
| EURGBP | 8324058 | 430 | 10 | 1266 | 2 | 8322360 |
| EURJPY | 8890523 | 675 | 227 | 1199 | 5 | 8888644 |
| EURNZD | 6847494 | 646 | 207 | 16 | 0 | 6846832 |
| EURUSD | 9044440 | 370 | 10 | 770 | 1 | 9043298 |
| GBPAUD | 7016627 | 488 | 64 | 19 | 0 | 7016120 |
| GBPCAD | 6979077 | 540 | 113 | 29 | 0 | 6978508 |
| GBPCHF | 8776384 | 466 | 45 | 744 | 3 | 8775171 |
| GBPJPY | 8879342 | 743 | 305 | 742 | 0 | 8877857 |
| GBPNZD | 6819269 | 488 | 67 | 5 | 0 | 6818776 |
| GBPUSD | 8929168 | 442 | 20 | 746 | 1 | 8927979 |
| NZDCAD | 6770397 | 444 | 22 | 7 | 0 | 6769946 |
| NZDCHF | 6802928 | 422 | 2 | 10 | 1 | 6802495 |
| NZDJPY | 7348978 | 526 | 85 | 13 | 0 | 7348439 |
| NZDUSD | 7301877 | 444 | 22 | 23 | 1 | 7301409 |
| USDCAD | 8116246 | 447 | 27 | 630 | 0 | 8115169 |
| USDCHF | 9021968 | 429 | 10 | 751 | 3 | 9020785 |
| USDJPY | 9007141 | 539 | 108 | 764 | 0 | 9005838 |
| WTI | 4341639 | 328 | 43 | 4 | 0 | 4341307 |
| XAGUSD | 5910078 | 739 | 312 | 6 | 0 | 5909333 |
| XAUUSD | 6192226 | 2456 | 1877 | 10 | 0 | 6189760 |

Duplicates on the source clock were removed (keep last) before conversion; no duplicate UTC timestamps remain. Bad ticks were removed only for FX; for gold, silver and oil, extreme moves were kept because they can be genuine. Binance: 0 duplicates removed.

## 6. Timezone and DST handling

- HistData timestamps carry no zone. The previous run verified the clock empirically against 08:30 New York news spikes on EURUSD: before 2019 the source clock equals America/New_York local time; from 2019 it equals Europe/London local time minus 5 hours. The two rules agree except in the weeks when US and EU daylight-saving switch dates differ, which is where the check discriminates.
- Conversion (`build_dataset.histdata_to_utc`): before 2019-01-01 localise to America/New_York; from 2019 add 5 h and localise to Europe/London; then convert to UTC. Rows landing on ambiguous or nonexistent local times are dropped; build_info records `dst_unresolved_dropped` = 0 for every symbol.
- The same conversion is applied to the tick-derived spread files, so spread bars line up with OHLC bars (99.98-100% of OHLC bars in the spread window have a spread).
- D1 sessions: 17:00 to 17:00 America/New_York, so the UTC stamp is 21:00 (US summer time) or 22:00 (winter). `trading_date` is the session end date.
- Binance is UTC natively (milliseconds, microseconds from 2025). Yahoo daily timestamps are kept as delivered.

## 7. WTI gap and the Yahoo patch

The previous run's notes say the WTI gap was patched with Yahoo CL=F hourly from Aug 2024. **The canonical WTI files on disk are not patched**: WTI M1/M15/H1/H4/D1 all jump from 2023-12-01 to 2026-06-28. The Yahoo CL=F and BZ=F hourly downloads exist in `raw/yahoo_intraday/` (2024-08-04 22:00 to 2026-12-24 18:00 UTC). They were converted here, with the existing `build_supplemental.yahoo_intraday()`, into `parquet/yahoo_intraday/{WTI,BRENT}/{SYM}_FUT_{H1,H4}.parquet` and listed as alternates.

They were not spliced into the canonical series because they are continuous front-month futures (roll effects possible), and splicing would mix instruments inside one series without a flag column. Where both exist, CL=F H1 tracks HistData WTI closely (median absolute difference about 0.03%, hourly-return correlation about 0.96 over 2,250 overlapping hours). The stretch 2023-12-01..2024-08-04 is not covered by any intraday source; Yahoo CL=F **daily** (`parquet/yahoo/WTI/WTI_D1.parquet`) covers it, with the April 2020 negative-price rows noted above.

## 8. Spread coverage

Dukascopy rate-limited the previous run (HTTP 429), so spreads were computed from HistData tick files (bid and ask) for 2015-01..2026-11. Spread = ask - bid in price units; per bar: mean, median, min, max, close and tick count. Sidecars: `parquet/spreads/<SYM>/<SYM>_<TF>_spread.parquet`.

| Symbol | TF | Months | Missing months | First | Last | Rows | Start | End | OHLC bar coverage in window | Median spread |
|---|---|---|---|---|---|---|---|---|---|---|
| AUDUSD | M15 | 143 | 0 | 201501 | 202611 | 292157 | 2015-01-01 | 2026-11-13 | 1.0 | 9e-05 |
| AUDUSD | H1 | 143 | 0 | 201501 | 202611 | 73046 | 2015-01-01 | 2026-11-13 | 1.0 | 9e-05 |
| AUDUSD | D1 | 143 | 0 | 201501 | 202611 | 3087 | 2014-12-31 | 2026-11-12 | 1.0 | 9e-05 |
| EURUSD | M15 | 143 | 0 | 201501 | 202611 | 292236 | 2015-01-01 | 2026-11-13 | 0.9998 | 3e-05 |
| EURUSD | H1 | 143 | 0 | 201501 | 202611 | 73066 | 2015-01-01 | 2026-11-13 | 0.9998 | 3e-05 |
| EURUSD | D1 | 143 | 0 | 201501 | 202611 | 3102 | 2014-12-31 | 2026-11-12 | 1.0 | 3e-05 |
| GBPUSD | M15 | 143 | 0 | 201501 | 202611 | 292147 | 2015-01-01 | 2026-11-13 | 0.9998 | 9e-05 |
| GBPUSD | H1 | 143 | 0 | 201501 | 202611 | 73043 | 2015-01-01 | 2026-11-13 | 0.9998 | 9e-05 |
| GBPUSD | D1 | 143 | 0 | 201501 | 202611 | 3100 | 2014-12-31 | 2026-11-12 | 1.0 | 8e-05 |
| NZDUSD | M15 | 143 | 0 | 201501 | 202611 | 292142 | 2015-01-01 | 2026-11-13 | 1.0 | 0.0001 |
| NZDUSD | H1 | 143 | 0 | 201501 | 202611 | 73052 | 2015-01-01 | 2026-11-13 | 1.0 | 0.0001 |
| NZDUSD | D1 | 143 | 0 | 201501 | 202611 | 3087 | 2014-12-31 | 2026-11-12 | 1.0 | 0.0001 |
| USDCAD | M15 | 143 | 0 | 201501 | 202611 | 292187 | 2015-01-01 | 2026-11-13 | 1.0 | 0.00011 |
| USDCAD | H1 | 143 | 0 | 201501 | 202611 | 73057 | 2015-01-01 | 2026-11-13 | 1.0 | 0.00011 |
| USDCAD | D1 | 143 | 0 | 201501 | 202611 | 3087 | 2014-12-31 | 2026-11-12 | 1.0 | 0.00011 |
| USDCHF | M15 | 143 | 0 | 201501 | 202611 | 292136 | 2015-01-01 | 2026-11-13 | 1.0 | 9e-05 |
| USDCHF | H1 | 143 | 0 | 201501 | 202611 | 73053 | 2015-01-01 | 2026-11-13 | 1.0 | 9e-05 |
| USDCHF | D1 | 143 | 0 | 201501 | 202611 | 3088 | 2014-12-31 | 2026-11-12 | 1.0 | 9e-05 |
| USDJPY | M15 | 143 | 0 | 201501 | 202611 | 292180 | 2015-01-01 | 2026-11-13 | 0.9998 | 0.005 |
| USDJPY | H1 | 143 | 0 | 201501 | 202611 | 73050 | 2015-01-01 | 2026-11-13 | 0.9998 | 0.005 |
| USDJPY | D1 | 143 | 0 | 201501 | 202611 | 3099 | 2014-12-31 | 2026-11-12 | 1.0 | 0.005 |
| XAUUSD | M15 | 77 | 66 | 201501 | 202108 | 129959 | 2015-01-01 | 2020-10-30 | 0.9418 | 0.35 |
| XAUUSD | H1 | 77 | 66 | 201501 | 202108 | 32680 | 2015-01-01 | 2020-10-30 | 0.9421 | 0.35 |
| XAUUSD | D1 | 77 | 66 | 201501 | 202108 | 1420 | 2015-01-01 | 2020-10-29 | 0.9429 | 0.35 |

- The OHLC files have **no `spread` column**, so `has_spread` is false for every canonical entry and apexbt falls back to the broker profile's typical spread. To use observed spreads, join the sidecar on `ts` (for example `spread_median` or `spread_close`).
- No spreads before 2015, none for M1/H4, and none for crosses, metals, oil or BTC.
- A previous-run process (`scripts/fetch_histdata_ticks_spreads.py`) was still downloading tick months while this report was written. The sidecars are a snapshot; re-run `scripts/build_supplemental.py` and then `scripts/build_manifest.py` after it finishes to pick up USDCAD and the remaining symbols.
- These are HistData's spreads, not Exness spreads.

## 9. Cross-source checks (quality_report.json)

| Series | Compared with | Overlap | Median abs diff % | Daily return corr | 2015+ | pre-2015 |
|---|---|---|---|---|---|---|
| AUDCAD | yahoo_D1 (FX compared at 00:00 UTC) | 2007-10-23..2026-11-13 | 0.0152 | 0.5949 | 0.9977 | 0.3027 |
| AUDCHF | yahoo_D1 (FX compared at 00:00 UTC) | 2008-04-03..2026-11-13 | 0.018 | 0.6811 | 0.998 | 0.4187 |
| AUDJPY | yahoo_D1 (FX compared at 00:00 UTC) | 2003-12-01..2026-11-13 | 0.0232 | 0.0303 | 0.9986 | 0.0128 |
| AUDNZD | yahoo_D1 (FX compared at 00:00 UTC) | 2007-10-23..2026-11-13 | 0.0153 | 0.675 | 0.9903 | 0.3971 |
| AUDUSD | yahoo_D1 (FX compared at 00:00 UTC) | 2006-05-16..2026-11-13 | 0.0158 | 0.5753 | 0.9986 | 0.2998 |
| BRENT | yahoo_D1 | 2010-11-15..2026-11-13 | 0.2296 | 0.9011 | 0.8992 | 0.9184 |
| CADCHF | yahoo_D1 (FX compared at 00:00 UTC) | 2008-04-03..2026-11-13 | 0.0141 | 0.7714 | 0.9985 | 0.5395 |
| CADJPY | yahoo_D1 (FX compared at 00:00 UTC) | 2007-03-19..2026-11-13 | 0.0141 | 0.5538 | 0.9985 | 0.2998 |
| CHFJPY | yahoo_D1 (FX compared at 00:00 UTC) | 2003-12-01..2026-11-13 | 0.0167 | 0.6009 | 0.9979 | 0.3711 |
| EURAUD | yahoo_D1 (FX compared at 00:00 UTC) | 2003-12-01..2026-11-13 | 0.0176 | 0.5807 | 0.9972 | 0.3048 |
| EURCAD | yahoo_D1 (FX compared at 00:00 UTC) | 2007-03-19..2026-11-13 | 0.0103 | 0.7004 | 0.9991 | 0.4368 |
| EURCHF | yahoo_D1 (FX compared at 00:00 UTC) | 2003-01-23..2026-11-13 | 0.0092 | 0.7884 | 0.9981 | 0.5642 |
| EURGBP | yahoo_D1 (FX compared at 00:00 UTC) | 2002-03-05..2026-11-13 | 0.0121 | 0.6015 | 0.8604 | 0.3615 |
| EURJPY | yahoo_D1 (FX compared at 00:00 UTC) | 2003-01-23..2026-11-13 | 0.0153 | 0.5436 | 0.9965 | 0.3414 |
| EURNZD | yahoo_D1 (FX compared at 00:00 UTC) | 2008-04-03..2026-11-13 | 0.0158 | 0.7469 | 0.998 | 0.4943 |
| EURUSD | yahoo_D1 (FX compared at 00:00 UTC) | 2003-12-01..2026-11-13 | 0.0125 | 0.4981 | 0.9987 | 0.2717 |
| GBPAUD | yahoo_D1 (FX compared at 00:00 UTC) | 2007-10-23..2026-11-13 | 0.0131 | 0.6404 | 0.9985 | 0.3562 |
| GBPCAD | yahoo_D1 (FX compared at 00:00 UTC) | 2007-10-23..2026-11-13 | 0.0105 | 0.7127 | 0.9978 | 0.3887 |
| GBPCHF | yahoo_D1 (FX compared at 00:00 UTC) | 2003-10-01..2026-11-13 | 0.0132 | 0.6966 | 0.9994 | 0.4008 |
| GBPJPY | yahoo_D1 (FX compared at 00:00 UTC) | 2003-12-01..2026-11-13 | 0.0167 | 0.575 | 0.9988 | 0.2966 |
| GBPNZD | yahoo_D1 (FX compared at 00:00 UTC) | 2008-04-03..2026-11-13 | 0.0137 | 0.7438 | 0.9987 | 0.493 |
| GBPUSD | yahoo_D1 (FX compared at 00:00 UTC) | 2003-12-01..2026-11-13 | 0.0117 | 0.6482 | 0.9993 | 0.3075 |
| NZDCAD | yahoo_D1 (FX compared at 00:00 UTC) | 2008-04-03..2026-11-13 | 0.0166 | 0.7415 | 0.9976 | 0.4731 |
| NZDCHF | yahoo_D1 (FX compared at 00:00 UTC) | 2008-04-03..2026-11-13 | 0.0199 | 0.7286 | 0.9978 | 0.4946 |
| NZDJPY | yahoo_D1 (FX compared at 00:00 UTC) | 2006-09-07..2026-11-13 | 0.0198 | 0.4943 | 0.9945 | 0.2696 |
| NZDUSD | yahoo_D1 (FX compared at 00:00 UTC) | 2005-08-16..2026-11-13 | 0.0189 | 0.6165 | 0.998 | 0.3624 |
| USDCAD | yahoo_D1 (FX compared at 00:00 UTC) | 2003-09-17..2026-11-13 | 0.0102 | 0.513 | 0.999 | 0.2514 |
| USDCHF | yahoo_D1 (FX compared at 00:00 UTC) | 2003-09-17..2026-11-13 | 0.0126 | 0.6319 | 0.9995 | 0.3718 |
| USDJPY | yahoo_D1 (FX compared at 00:00 UTC) | 2000-05-31..2026-11-13 | 0.0174 | 0.4972 | 0.9989 | 0.2567 |
| WTI | yahoo_D1 | 2010-11-15..2026-11-13 | 0.2482 | 0.9312 | 0.9304 | 0.9373 |
| XAGUSD | yahoo_D1 | 2009-05-04..2026-11-13 | 0.3008 | 0.8984 | 0.8961 | 0.9031 |
| XAUUSD | yahoo_D1 | 2009-03-16..2026-11-13 | 0.1852 | 0.8958 | 0.8948 | 0.8974 |
| WTI_vs_eia | EIA_WTI_SPOT | 2010-11-15..2026-11-13 | 0.3214 | 0.8612 | 0.8528 | 0.9321 |
| BRENT_vs_eia | EIA_BRENT_SPOT | 2010-11-15..2026-11-13 | 1.2635 | 0.7509 | 0.7607 | 0.6625 |
| BTCUSD | yahoo_BTC-USD_D1 | .. | 0.0887 | 0.9914 |  |  |

FX levels agree closely (median difference about 0.01-0.02%). Return correlations are high from 2015 and weak before, which points to Yahoo's pre-2015 FX daily bars (different day boundary / Sunday bars) rather than HistData errors. EURGBP stays at 0.86 even after 2015. Brent vs EIA Brent spot is loose (median difference 1.3%) because HistData BRENT is a CFD and EIA is dated-spot.

## 10. Known limitations per series

- **AUDCAD**: volume column is all-NaN (HistData volume is always 0); missing bars excl. closures: 2947 (0.622% of expected); internal gaps: 118; spike bars flagged (not removed): 8; missing bars excl. closures: 1327 (1.115% of expected); internal gaps: 715; spike bars flagged (not removed): 1; missing bars excl. closures: 113 (0.367% of expected); internal gaps: 24; missing weekdays: 34; thin days (<300 M1 bars): 9
- **AUDCHF**: volume column is all-NaN (HistData volume is always 0); missing bars excl. closures: 3090 (0.667% of expected); internal gaps: 138; spike bars flagged (not removed): 11; missing bars excl. closures: 1325 (1.139% of expected); internal gaps: 699; spike bars flagged (not removed): 4; missing bars excl. closures: 113 (0.376% of expected); internal gaps: 25; spike bars flagged (not removed): 1; missing weekdays: 19; thin days (<300 M1 bars): 8
- **AUDJPY**: source gap 2011-12-30..2012-10-01 and 2012-11-01..2013-01-02 (only 24 D1 bars in 2012); bad ticks 2005-05-01..2005-05-15 removed at build (14,295 M1 rows); volume column is all-NaN (HistData volume is always 0); missing bars excl. closures: 3681 (0.637% of expected); internal gaps: 133; spike bars flagged (not removed): 15; quality_report.json predates the AUDJPY rebuild; its jump/missing counts for AUDJPY are stale; missing bars excl. closures: 1533 (1.054% of expected); internal gaps: 769; spike bars flagged (not removed): 2; missing bars excl. closures: 148 (0.394% of expected); internal gaps: 39; spike bars flagged (not removed): 4; missing weekdays: 268; thin days (<300 M1 bars): 5
- **AUDNZD**: volume column is all-NaN (HistData volume is always 0); missing bars excl. closures: 3259 (0.687% of expected); internal gaps: 132; spike bars flagged (not removed): 20; missing bars excl. closures: 1376 (1.155% of expected); internal gaps: 703; spike bars flagged (not removed): 2; missing bars excl. closures: 124 (0.403% of expected); internal gaps: 25; missing weekdays: 31; thin days (<300 M1 bars): 11
- **AUDUSD**: sparse early history: repeated multi-week gaps Jul 2000..May 2001; volume column is all-NaN (HistData volume is always 0); missing bars excl. closures: 9094 (1.453% of expected); internal gaps: 232; spike bars flagged (not removed): 21; missing bars excl. closures: 2789 (1.77% of expected); internal gaps: 817; spike bars flagged (not removed): 12; missing bars excl. closures: 411 (1.009% of expected); internal gaps: 93; spike bars flagged (not removed): 5; missing weekdays: 291; thin days (<300 M1 bars): 126
- **BRENT**: commodity CFD session breaks (daily ~1h break) counted partly as missing by the generic FX grid; volume column is all-NaN (HistData volume is always 0); missing bars excl. closures: 36820 (9.522% of expected); internal gaps: 3365; spike bars flagged (not removed): 5; missing bars excl. closures: 9446 (9.719% of expected); internal gaps: 3792; spike bars flagged (not removed): 2; missing bars excl. closures: 225 (0.9% of expected); internal gaps: 129; missing weekdays: 36; thin days (<300 M1 bars): 11
- **BTCUSD**: BTCUSDT spot on Binance used as BTCUSD proxy; after the 2018-02-08 outage, bars from 2018-02-09 09:28:14.789 UTC are offset by 14.789 s from the grid (source artefact); missing bars: 562 (0.171%); exchange maintenance gaps, largest 2018-02-08..09; missing bars: 127 (0.155%); exchange maintenance gaps, largest 2018-02-08..09; missing bars: 17 (0.083%); exchange maintenance gaps, largest 2018-02-08..09
- **CADCHF**: volume column is all-NaN (HistData volume is always 0); missing bars excl. closures: 2934 (0.634% of expected); internal gaps: 120; spike bars flagged (not removed): 8; missing bars excl. closures: 1315 (1.131% of expected); internal gaps: 709; spike bars flagged (not removed): 2; missing bars excl. closures: 112 (0.373% of expected); internal gaps: 24; missing weekdays: 18; thin days (<300 M1 bars): 9
- **CADJPY**: volume column is all-NaN (HistData volume is always 0); missing bars excl. closures: 2852 (0.584% of expected); internal gaps: 113; spike bars flagged (not removed): 18; missing bars excl. closures: 1316 (1.072% of expected); internal gaps: 721; spike bars flagged (not removed): 4; missing bars excl. closures: 110 (0.347% of expected); internal gaps: 23; spike bars flagged (not removed): 1; missing weekdays: 20; thin days (<300 M1 bars): 4
- **CARRY_3M_DIFF**: not OHLC: columns symbol, date (naive), base_rate, quote_rate, diff_base_minus_quote; timeframe label D1 is a lookup key only; observations are monthly; ends 2026-01 for EUR/GBP pairs, 2026-11 otherwise
- **CHFJPY**: volume column is all-NaN (HistData volume is always 0); missing bars excl. closures: 4116 (0.685% of expected); internal gaps: 149; spike bars flagged (not removed): 19; missing bars excl. closures: 1606 (1.062% of expected); internal gaps: 759; spike bars flagged (not removed): 7; missing bars excl. closures: 162 (0.415% of expected); internal gaps: 44; spike bars flagged (not removed): 4; missing weekdays: 31; thin days (<300 M1 bars): 4
- **EURAUD**: volume column is all-NaN (HistData volume is always 0); missing bars excl. closures: 4546 (0.757% of expected); internal gaps: 183; spike bars flagged (not removed): 7; missing bars excl. closures: 1660 (1.1% of expected); internal gaps: 746; spike bars flagged (not removed): 3; missing bars excl. closures: 172 (0.441% of expected); internal gaps: 47; spike bars flagged (not removed): 2; missing weekdays: 38; thin days (<300 M1 bars): 9
- **EURCAD**: volume column is all-NaN (HistData volume is always 0); missing bars excl. closures: 2929 (0.599% of expected); internal gaps: 125; spike bars flagged (not removed): 7; missing bars excl. closures: 1302 (1.06% of expected); internal gaps: 702; missing bars excl. closures: 109 (0.344% of expected); internal gaps: 22; missing weekdays: 20; thin days (<300 M1 bars): 7
- **EURCHF**: volume column is all-NaN (HistData volume is always 0); missing bars excl. closures: 4293 (0.707% of expected); internal gaps: 170; spike bars flagged (not removed): 50; missing bars excl. closures: 1626 (1.062% of expected); internal gaps: 759; spike bars flagged (not removed): 25; missing bars excl. closures: 161 (0.407% of expected); internal gaps: 42; spike bars flagged (not removed): 9; missing weekdays: 89; thin days (<300 M1 bars): 28
- **EURGBP**: volume column is all-NaN (HistData volume is always 0); missing bars excl. closures: 4003 (0.657% of expected); internal gaps: 143; spike bars flagged (not removed): 20; missing bars excl. closures: 1577 (1.029% of expected); internal gaps: 743; spike bars flagged (not removed): 7; missing bars excl. closures: 159 (0.402% of expected); internal gaps: 41; spike bars flagged (not removed): 3; missing weekdays: 50; thin days (<300 M1 bars): 23
- **EURJPY**: volume column is all-NaN (HistData volume is always 0); missing bars excl. closures: 4200 (0.689% of expected); internal gaps: 154; spike bars flagged (not removed): 25; missing bars excl. closures: 1613 (1.052% of expected); internal gaps: 742; spike bars flagged (not removed): 9; missing bars excl. closures: 167 (0.422% of expected); internal gaps: 44; spike bars flagged (not removed): 5; missing weekdays: 49; thin days (<300 M1 bars): 15
- **EURNZD**: volume column is all-NaN (HistData volume is always 0); missing bars excl. closures: 3003 (0.649% of expected); internal gaps: 118; spike bars flagged (not removed): 10; missing bars excl. closures: 1345 (1.156% of expected); internal gaps: 724; spike bars flagged (not removed): 2; missing bars excl. closures: 114 (0.379% of expected); internal gaps: 23; missing weekdays: 20; thin days (<300 M1 bars): 11
- **EURUSD**: volume column is all-NaN (HistData volume is always 0); missing bars excl. closures: 4916 (0.76% of expected); internal gaps: 171; spike bars flagged (not removed): 41; missing bars excl. closures: 1806 (1.11% of expected); internal gaps: 786; spike bars flagged (not removed): 9; missing bars excl. closures: 194 (0.461% of expected); internal gaps: 57; spike bars flagged (not removed): 1; missing weekdays: 89; thin days (<300 M1 bars): 46
- **GBPAUD**: volume column is all-NaN (HistData volume is always 0); missing bars excl. closures: 3298 (0.696% of expected); internal gaps: 121; spike bars flagged (not removed): 5; missing bars excl. closures: 1408 (1.182% of expected); internal gaps: 718; spike bars flagged (not removed): 1; missing bars excl. closures: 131 (0.426% of expected); internal gaps: 26; missing weekdays: 33; thin days (<300 M1 bars): 11
- **GBPCAD**: volume column is all-NaN (HistData volume is always 0); missing bars excl. closures: 3217 (0.679% of expected); internal gaps: 122; spike bars flagged (not removed): 5; missing bars excl. closures: 1395 (1.172% of expected); internal gaps: 724; spike bars flagged (not removed): 1; missing bars excl. closures: 127 (0.413% of expected); internal gaps: 26; missing weekdays: 34; thin days (<300 M1 bars): 12
- **GBPCHF**: volume column is all-NaN (HistData volume is always 0); missing bars excl. closures: 4328 (0.722% of expected); internal gaps: 164; spike bars flagged (not removed): 7; missing bars excl. closures: 1649 (1.093% of expected); internal gaps: 770; spike bars flagged (not removed): 3; missing bars excl. closures: 165 (0.423% of expected); internal gaps: 48; spike bars flagged (not removed): 2; missing weekdays: 41; thin days (<300 M1 bars): 6
- **GBPJPY**: volume column is all-NaN (HistData volume is always 0); missing bars excl. closures: 4177 (0.689% of expected); internal gaps: 159; spike bars flagged (not removed): 11; missing bars excl. closures: 1607 (1.055% of expected); internal gaps: 746; spike bars flagged (not removed): 6; missing bars excl. closures: 160 (0.406% of expected); internal gaps: 42; spike bars flagged (not removed): 1; missing weekdays: 49; thin days (<300 M1 bars): 15
- **GBPNZD**: volume column is all-NaN (HistData volume is always 0); missing bars excl. closures: 3225 (0.698% of expected); internal gaps: 126; spike bars flagged (not removed): 7; missing bars excl. closures: 1393 (1.198% of expected); internal gaps: 728; spike bars flagged (not removed): 2; missing bars excl. closures: 125 (0.416% of expected); internal gaps: 27; missing weekdays: 21; thin days (<300 M1 bars): 11
- **GBPUSD**: volume column is all-NaN (HistData volume is always 0); missing bars excl. closures: 5027 (0.778% of expected); internal gaps: 185; spike bars flagged (not removed): 53; missing bars excl. closures: 1825 (1.121% of expected); internal gaps: 791; spike bars flagged (not removed): 6; missing bars excl. closures: 193 (0.459% of expected); internal gaps: 57; spike bars flagged (not removed): 1; missing weekdays: 88; thin days (<300 M1 bars): 54
- **NATGAS**: only daily data; no intraday NATGAS in the free data set; continuous futures: roll jumps possible; not a spot/CFD price; OHLC envelope violations (high < max(open, close) or low > min(open, close)): 32
- **NZDCAD**: volume column is all-NaN (HistData volume is always 0); missing bars excl. closures: 2869 (0.62% of expected); internal gaps: 112; spike bars flagged (not removed): 8; missing bars excl. closures: 1314 (1.13% of expected); internal gaps: 717; spike bars flagged (not removed): 2; missing bars excl. closures: 112 (0.373% of expected); internal gaps: 23; missing weekdays: 19; thin days (<300 M1 bars): 9
- **NZDCHF**: volume column is all-NaN (HistData volume is always 0); missing bars excl. closures: 3021 (0.653% of expected); internal gaps: 130; spike bars flagged (not removed): 35; missing bars excl. closures: 1325 (1.139% of expected); internal gaps: 707; spike bars flagged (not removed): 8; missing bars excl. closures: 113 (0.376% of expected); internal gaps: 24; spike bars flagged (not removed): 2; missing weekdays: 19; thin days (<300 M1 bars): 8
- **NZDJPY**: volume column is all-NaN (HistData volume is always 0); missing bars excl. closures: 3322 (0.662% of expected); internal gaps: 143; spike bars flagged (not removed): 23; missing bars excl. closures: 1380 (1.094% of expected); internal gaps: 700; spike bars flagged (not removed): 3; missing bars excl. closures: 123 (0.378% of expected); internal gaps: 25; spike bars flagged (not removed): 2; missing weekdays: 22; thin days (<300 M1 bars): 8
- **NZDUSD**: volume column is all-NaN (HistData volume is always 0); missing bars excl. closures: 3018 (0.572% of expected); internal gaps: 129; spike bars flagged (not removed): 11; missing bars excl. closures: 1322 (0.997% of expected); internal gaps: 703; spike bars flagged (not removed): 3; missing bars excl. closures: 113 (0.33% of expected); internal gaps: 25; missing weekdays: 25; thin days (<300 M1 bars): 10
- **USDCAD**: source gap 2000-06-13..2001-01-02; volume column is all-NaN (HistData volume is always 0); missing bars excl. closures: 5042 (0.802% of expected); internal gaps: 197; spike bars flagged (not removed): 69; missing bars excl. closures: 1831 (1.15% of expected); internal gaps: 811; spike bars flagged (not removed): 19; missing bars excl. closures: 192 (0.466% of expected); internal gaps: 55; missing weekdays: 228; thin days (<300 M1 bars): 72
- **USDCHF**: volume column is all-NaN (HistData volume is always 0); missing bars excl. closures: 5007 (0.775% of expected); internal gaps: 178; spike bars flagged (not removed): 65; missing bars excl. closures: 1812 (1.114% of expected); internal gaps: 779; spike bars flagged (not removed): 12; missing bars excl. closures: 194 (0.462% of expected); internal gaps: 56; spike bars flagged (not removed): 7; missing weekdays: 96; thin days (<300 M1 bars): 43
- **USDJPY**: volume column is all-NaN (HistData volume is always 0); missing bars excl. closures: 4889 (0.755% of expected); internal gaps: 164; spike bars flagged (not removed): 94; missing bars excl. closures: 1815 (1.115% of expected); internal gaps: 794; spike bars flagged (not removed): 12; missing bars excl. closures: 196 (0.466% of expected); internal gaps: 58; spike bars flagged (not removed): 5; missing weekdays: 86; thin days (<300 M1 bars): 31
- **WTI**: HistData gap 2023-12-01..2026-06-28 (no HistData WTI files for 2024-01..2026-05); NOT patched in the canonical file; gap 2017-02-17..2017-02-26; commodity CFD session breaks (daily ~1h break) counted partly as missing by the generic FX grid; volume column is all-NaN (HistData volume is always 0); missing bars excl. closures: 6314 (1.978% of expected); internal gaps: 470; spike bars flagged (not removed): 11; missing bars excl. closures: 3338 (4.05% of expected); internal gaps: 2323; spike bars flagged (not removed): 1; missing bars excl. closures: 76 (0.355% of expected); internal gaps: 18; missing weekdays: 705; thin days (<300 M1 bars): 7
- **XAGUSD**: commodity CFD session breaks (daily ~1h break) counted partly as missing by the generic FX grid; volume column is all-NaN (HistData volume is always 0); missing bars excl. closures: 5051 (1.208% of expected); internal gaps: 269; spike bars flagged (not removed): 20; missing bars excl. closures: 3822 (3.538% of expected); internal gaps: 2884; spike bars flagged (not removed): 4; missing bars excl. closures: 101 (0.359% of expected); internal gaps: 21; spike bars flagged (not removed): 2; missing weekdays: 41; thin days (<300 M1 bars): 9
- **XAUUSD**: commodity CFD session breaks (daily ~1h break) counted partly as missing by the generic FX grid; volume column is all-NaN (HistData volume is always 0); missing bars excl. closures: 4582 (1.087% of expected); internal gaps: 236; spike bars flagged (not removed): 11; missing bars excl. closures: 3761 (3.455% of expected); internal gaps: 2900; spike bars flagged (not removed): 2; missing bars excl. closures: 98 (0.346% of expected); internal gaps: 20; missing weekdays: 42; thin days (<300 M1 bars): 8

General limitations:

- HistData prices are bid only; no broker (Exness) price history is included. Broker-specific spreads, swaps and contract specs come from the broker profiles / MT5.
- HistData M1 volume is always 0, stored as NaN. Only Binance BTCUSD has real volume.
- Free sources end at different dates: HistData 2026-11-13, Binance 2026-12-24, Yahoo 2026-12-24/25.
- CARRY_3M_DIFF is a monthly long table (28 pairs) of 3-month rate differentials, not OHLC. It is in the manifest under timeframe D1 only as a lookup key; apexbt's OHLC loader rejects it, so read it with pandas.
- EIA WTI futures curve (C1-C4) ends 2024-04-05, when EIA discontinued the series.

## 11. Disk usage

See README.md.
