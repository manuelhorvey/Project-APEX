# 04 Broker Profiles

Status: **implemented** and **tested** (`apex.brokers.profiles`, [ADR-0003](../decisions/0003-broker-agnostic-broker-profiles.md)).

APEX is broker-agnostic: broker-specific contract sizes, tick values, lot limits, symbol names and costs live in profile files under [`research/brokers/profiles/`](../../research/brokers/profiles/). `APEX_PROFILES_DIR` overrides the directory. Runtime configs select a profile with `broker_profile` (default `exness-standard-cent`).

| Profile id | Account type | Currency unit | Commission (profile) | Origin |
| --- | --- | --- | --- | --- |
| `exness-standard` | Standard | USD factor 1 | none (spread only) | public documentation snapshot, 2026-12-25 |
| `exness-standard-cent` | Standard Cent | USC, factor 100 (balance shown in cents) | none | public documentation snapshot, 2026-12-25 |
| `exness-pro` | Pro | USD factor 1 | none (spread only; profile notes this is not verifiable from `symbol_info`) | MT5 live snapshot, 2026-12-25 |
| `icmarkets-standard` | Standard | — | — | public documentation snapshot (reference profile) |

Standard Cent contract sizes are 1/100 of the standard symbol, so the same price move risks about 1/100 as much per lot. This matters for small balances; see [10](10-horizons-and-capital-tiers.md).

Profile values are snapshots. Spreads change with market conditions; the scalping layer uses live bid/ask quotes rather than profile spreads for its cost checks. Research notes: [`research/brokers/README.md`](../../research/brokers/README.md).

## Exness Cost Comparison (Round 2 Research Note, 2026-12-31)

Round 2 of the scalping walk-forward study ([`research/scalping/results_r2/RESULTS_R2.md`](../../research/scalping/results_r2/RESULTS_R2.md)) modeled Exness Standard, Pro, Raw Spread (fixed commission up to `$3.50/lot/side` on FX/XAUUSD, `$2.00/lot/side` on BTCUSD), and Zero (`0.0` pip typical spread on top-30 instruments + per-instrument commission: `$5.50/lot/side` XAUUSD, `$4.375/lot/side` BTCUSD). On FX majors, Raw Spread's `$7.00/lot` round-turn commission plus raw spread is comparable to or slightly above Pro's spread-only cost; Zero is marginally cheaper on `EURUSD`/`USDJPY`, and Raw Spread is materially cheaper on `BTCUSD`. None of the four account types produced a statistically valid scalping edge (`0 / 320` passed; verdict **NO TRADE**), so switching demo account types for scalping is not justified by current evidence.
