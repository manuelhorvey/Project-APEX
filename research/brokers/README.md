# Broker profiles and minimum-lot feasibility (Gate 2)

Research only. This directory records the broker-agnostic broker profile design and the minimum-lot feasibility study carried out in Gate 2 (task APEX-G2-F). Nothing here connects to a broker or places trades.

## Contents

| Path | Description |
| --- | --- |
| [broker-profile-schema.md](broker-profile-schema.md) | Draft schema for a broker profile (account layer and symbol layer, MT5 field mapping). |
| [feasibility-method.md](feasibility-method.md) | Method for computing minimum-lot risk and feasibility from a profile. |
| [feasibility.md](feasibility.md) | Results for Exness Standard, Exness Standard Cent and IC Markets Standard at $500 equity and 1% risk. |
| [feasibility.json](feasibility.json) | Full computed results behind `feasibility.md`. |
| [architecture-proposal.md](architecture-proposal.md) | Proposal for a broker-agnostic instrument and feasibility layer, recorded as [ADR-0003](../../docs/decisions/0003-broker-agnostic-broker-profiles.md) (Proposed). |
| [profiles/](profiles/) | Example profiles built from public broker documentation. They are `public_documentation_snapshot` profiles: planning only, to be confirmed against a live MT5 snapshot. |
| [scripts/](scripts/) | Research scripts that build the profiles and compute the results. |

## Scripts

Run from this directory (`research/brokers/`):

```bash
uv run python scripts/build_profiles.py        # writes profiles/*.json
uv run python scripts/to_yaml.py profiles/exness-standard-cent.json profiles/exness-standard-cent.yaml
uv run python scripts/feasibility.py          # writes feasibility.json (needs the price data below)
uv run python scripts/make_tables.py          # prints the tables and writes feasibility_tables.md
```

The scripts were reformatted and linted for the repository (Ruff) and their file paths were made relative. Their outputs were checked to be identical to the original Gate 2 outputs, except the `generated` timestamp that `feasibility.py` writes.

`feasibility.py` accepts `--gate1-data`, `--extra-data`, `--profiles` and `--output`.

## Price data (not stored in the repository)

Market data is excluded from Git (see `.gitignore`). The inputs were daily bars from the Yahoo Finance chart API (`query1.finance.yahoo.com`), `interval=1d`, `range=6mo`, downloaded on 2026-12-25:

| Directory (default) | Files | Yahoo symbols |
| --- | --- | --- |
| `data/gate1/` | Gate 1 downloads | `EURUSDX.json` (EURUSD=X), `GBPUSDX.json`, `USDJPYX.json`, `AUDUSDX.json`, `EURGBPX.json`, `GBPJPYX.json`, `GCF.json` (GC=F), `SIF.json` (SI=F), `CLF.json` (CL=F), `BZF.json` (BZ=F), `NGF.json` (NG=F), `BTC-USD.json` |
| `data/extra/` | Extra downloads for Gate 2 | `USDCHFX.json`, `NZDUSDX.json`, `USDCADX.json`, `EURJPYX.json`, `AUDJPYX.json`, `AUDCADX.json`, `GBPCHFX.json`, `CHFJPYX.json`, `NZDJPYX.json` |

To regenerate, download each symbol with `interval=1d&range=6mo` and save the JSON response under the file name above, or point `--gate1-data` and `--extra-data` at directories that hold those files. A fresh download covers a later six-month window, so ATR values and borderline pass/fail results will differ from the recorded `feasibility.json`. Exact reproduction requires the 2026-12-25 snapshot. `feasibility.json` records each instrument's source file label, first and last bar and bar count.

The downloaded broker specification pages and PDFs used to build the profiles are not stored either. Each profile lists its sources by URL in its `sources` object.

## Sources and working notes

The downloaded sources and working notes referenced in the broker reports (including downloaded broker specification pages and PDFs) were intentionally not committed, because of copyright and size. They are kept in the research workspace.

## Exness Pro live snapshot

`profiles/exness-pro.json` (and `profiles/exness-pro.yaml`) is an
`mt5_live_snapshot` profile exported by
`scripts/export_exness_pro_profile.py` through the read-only MT5 bridge on
`127.0.0.1:18812`. The exporter never calls a trading function and never reads
the account password. Symbol paths on demo server `Exness-MT5Trial9` are rooted
at `Pro`, and symbols have no suffix. Canonical names map as WTI=`USOIL`,
BRENT=`UKOIL`, NATGAS=`XNGUSD`.

### Server timezone

MT5 bar and tick timestamps are broker **server** time. The conversion used by
the bridge labels that server wall clock as UTC, so the offset has to be checked
before joining Exness bars to UTC data.

On 2026-12-25 the BTCUSD tick timestamp matched the box UTC clock within one
second. BTCUSD D1 bars open at 00:00 on that clock, and H4 bars align to
00/04/08/12/16/20. Observed FX H1 coverage starts on Sunday at 22:00, which is
the winter FX week open in UTC. **Exness-MT5Trial9 server time is UTC
(offset 0).** This is a winter measurement; the offset is exactly zero, so the
server is not on the common UTC+2/+3 broker clock.

Trade sessions in the Pro profile are observed from recent H1 bars, not from
`symbol_info_session_*`, which the read-only bridge does not expose.
