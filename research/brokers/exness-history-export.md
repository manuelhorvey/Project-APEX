# Exness MT5 history export

Research only. `scripts/export_exness_history.py` pulls the APEX universe from
the read-only MT5 bridge and writes Parquet outside Git:

`/workspace/apex-research/exness-data/`

- `parquet/{CANONICAL}/{CANONICAL}_{TF}.parquet` for D1, H4, H1 and M15
- `manifest.json` in the Gate 3 harness shape (`files` entries with `symbol`,
  `timeframe`, `path`, `start`, `end`, `rows`, `has_spread`, `issues`)
- `QUALITY.md`

Columns: `ts` (bar open, UTC), `open`, `high`, `low`, `close`, `volume`
(tick volume), `spread_points` (raw MT5 spread), `spread` (price units =
points × symbol point). The forming bar is dropped. Duplicate timestamps are
removed.

Server time on `Exness-MT5Trial9` is UTC, so stored timestamps are the MT5
timestamps unchanged. See the server-timezone note in `README.md`.

Canonical file names are used. Broker symbols are WTI=`USOIL`, BRENT=`UKOIL`,
NATGAS=`XNGUSD`; the others match the canonical name and have no suffix.

## Run

```bash
cd research/brokers
/workspace/mt5/bridge/.venv/bin/python scripts/export_exness_history.py \
  --out /workspace/apex-research/exness-data
```

## Coverage observed so far

The export was started in the background on 2026-12-25. Completed series at the
time of this note:

| Symbol | TF | Rows | Start (UTC) | End (UTC) |
| --- | --- | ---: | --- | --- |
| EURUSD | D1 | 2647 | 2018-07-03 00:00 | 2026-12-24 00:00 |
| EURUSD | H4 | 9721 | 2018-07-03 00:00 | 2026-12-24 20:00 |
| EURUSD | H1 | 34867 | 2018-07-03 00:00 | 2026-12-24 21:00 |
| EURUSD | M15 | 100000 | 2022-12-20 02:15 | 2026-12-24 21:45 |
| GBPUSD | D1 | 2647 | 2018-07-03 00:00 | 2026-12-24 00:00 |
| GBPUSD | H4 | 9790 | 2018-07-03 00:00 | 2026-12-24 20:00 |
| GBPUSD | H1 | 34937 | 2018-07-03 00:00 | 2026-12-24 21:00 |
| GBPUSD | M15 | 100000 | 2022-12-20 01:15 | 2026-12-24 21:45 |
| USDJPY | D1 | 2647 | 2018-07-03 00:00 | 2026-12-24 00:00 |
| USDJPY | H4 | 9721 | 2018-07-03 00:00 | 2026-12-24 20:00 |
| USDJPY | H1 | 34867 | 2018-07-03 00:00 | 2026-12-24 21:00 |

Findings:

- Daily history on this demo starts on 2018-07-03, not in 2009. The free
  long-history set remains the backbone for earlier years.
- M15 stops at exactly 100,000 bars, starting 2022-12-20. That is the terminal
  bar cap, so earlier M15 history is not available through this pull.
- On EURUSD and GBPUSD, H4 and H1 bars from 2018 through 2020 are daily bars
  (modal step 86,400 seconds). True H4/H1 spacing starts in 2021. The quality
  report flags years whose modal step is coarser than the requested timeframe.
- The last closed FX bar is 2026-12-24 because 2026-12-25 is Christmas Day and
  the FX market is closed.

The pull continues in the background. Full coverage is in
`/workspace/apex-research/exness-data/QUALITY.md` once the script finishes.
