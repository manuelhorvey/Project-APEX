# Live Exness Pro specs vs public Standard and Standard Cent profiles

Research only. Compared on 2026-12-25. The live side is
`profiles/exness-pro.json`, an `mt5_live_snapshot` read through the read-only
MT5 bridge from demo server `Exness-MT5Trial9`. The public side is
`profiles/exness-standard.json` and `profiles/exness-standard-cent.json`,
both `public_documentation_snapshot` profiles. No trading function was called.

## Account layer

| Field | Live Pro | Public Standard | Public Standard Cent |
| --- | --- | --- | --- |
| Origin | `mt5_live_snapshot` | public documentation | public documentation |
| Entity / server | Exness Technologies Ltd / `Exness-MT5Trial9` | entity depends on registration | entity depends on registration |
| Account currency | USD | USD (assumed for the $500 example) | USC (cents) |
| Currency unit factor | 1 | 1 | 100 |
| Symbol suffix | none | `m` | `c` |
| Leverage | 1000 (live `ACCOUNT_LEVERAGE`) | "1:Unlimited if eligible" | "1:Unlimited" |
| Margin call | 30% | 60% | 60% |
| Stop out | 0% | 0% | 0% |
| Margin mode | hedging | not published | not published |
| Commission | none assumed (spread-only); not visible in `symbol_info` | none | none |
| Server timezone | UTC (offset 0) | not applicable | not applicable |

Differences that matter:

- **Margin call is 30% on this Pro demo, versus 60% published for Standard and Standard Cent.** This is an account-type difference, not a contradiction of the Standard pages.
- **Leverage is 1:1000 on the demo.** Public Standard text says unlimited if eligible, with entity caps. The live number is the demo setting and should not be treated as the live-account maximum.
- **No symbol suffix on Pro.** Standard MT5 symbols use `-m` and Cent symbols use `-c`. Canonical mapping on Pro is the plain name, except WTI=`USOIL`, BRENT=`UKOIL`, NATGAS=`XNGUSD`.
- The demo reports `trade_allowed=true`. APEX still uses the connection read-only; the bridge rejects trading functions.

## Symbol layer

Contract size and minimum volume on live Pro match the public Standard profile for every APEX instrument. Cent contract sizes are 1/100 of those values, as the public Cent rule says.

| Canonical | Pro symbol | Pro contract | Std contract | Cent contract | Pro min lot | Pro step | Pro max lot | Pro digits | Stops level |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| EURUSD | EURUSD | 100000 | 100000 | 1000 | 0.01 | 0.01 | 200 | 5 | 0 |
| GBPUSD | GBPUSD | 100000 | 100000 | 1000 | 0.01 | 0.01 | 200 | 5 | 0 |
| USDJPY | USDJPY | 100000 | 100000 | 1000 | 0.01 | 0.01 | 300 | 3 | 0 |
| USDCHF | USDCHF | 100000 | 100000 | 1000 | 0.01 | 0.01 | 200 | 5 | 0 |
| AUDUSD | AUDUSD | 100000 | 100000 | 1000 | 0.01 | 0.01 | 200 | 5 | 0 |
| NZDUSD | NZDUSD | 100000 | 100000 | 1000 | 0.01 | 0.01 | 200 | 5 | 0 |
| USDCAD | USDCAD | 100000 | 100000 | 1000 | 0.01 | 0.01 | 200 | 5 | 0 |
| EURGBP | EURGBP | 100000 | 100000 | 1000 | 0.01 | 0.01 | 200 | 5 | 0 |
| GBPJPY | GBPJPY | 100000 | 100000 | 1000 | 0.01 | 0.01 | 200 | 3 | 0 |
| EURJPY | EURJPY | 100000 | 100000 | 1000 | 0.01 | 0.01 | 200 | 3 | 0 |
| AUDJPY | AUDJPY | 100000 | 100000 | 1000 | 0.01 | 0.01 | 200 | 3 | 0 |
| AUDCAD | AUDCAD | 100000 | 100000 | 1000 | 0.01 | 0.01 | 200 | 5 | 0 |
| GBPCHF | GBPCHF | 100000 | 100000 | 1000 | 0.01 | 0.01 | 200 | 5 | 0 |
| CHFJPY | CHFJPY | 100000 | 100000 | 1000 | 0.01 | 0.01 | 200 | 3 | 0 |
| NZDJPY | NZDJPY | 100000 | 100000 | 1000 | 0.01 | 0.01 | 200 | 3 | 0 |
| XAUUSD | XAUUSD | 100 | 100 | 1 | 0.01 | 0.01 | 200 | 3 | 0 |
| XAGUSD | XAGUSD | 5000 | 5000 | 50 | 0.01 | 0.01 | 200 | 3 | 0 |
| WTI | USOIL | 1000 | 1000 | 10 | 0.01 | 0.01 | 100 | 3 | 0 |
| BRENT | UKOIL | 1000 | 1000 | 10 | 0.01 | 0.01 | 100 | 3 | 0 |
| NATGAS | XNGUSD | 10000 | 10000 | not offered | 0.01 | 0.01 | 20 | 4 | 0 |
| BTCUSD | BTCUSD | 1 | 1 | 0.01 | 0.01 | 0.01 | 200 | 2 | 0 |

Agreements:

- All 21 APEX instruments are offered on this Pro server, including NATGAS. Public Cent does not offer NATGAS.
- Minimum volume is 0.01 everywhere it is published.
- Triple-swap weekday agrees where both sides have a value: Wednesday for FX and metals, Thursday for USDCAD, Friday for WTI, BRENT and BTCUSD, and no triple-swap day for NATGAS. The NATGAS wording differs ("none (no triple-swap day)" vs "none (XNGUSD: no triple swap)") but the meaning is the same.
- USDJPY max volume 300 matches the Standard note that USDJPY daytime max is 300 on MT5.
- Gold contract 100 oz, silver 5000 oz, oil 1000 barrels, natgas 10000, BTC 1 BTC match Standard.

Filled in by the live snapshot, previously unknown on the public profiles:

- Volume step 0.01, digits, point, tick size, tick value, stops level 0 and freeze level 0.
- Swap long/short in points. Public profiles left swap values null.
- Observed H1 median spread. Public pages only published "from" minimums, and `spread_typical_published` is null on both public Exness profiles.

Not contradictions, but caveats:

- `SYMBOL_SPREAD` on the snapshot is the last quote on Christmas Day, when FX, metals and energy were closed, so several snapshot spreads are stale or wide. Use `spread_observed_h1` (median of closed H1 bars over about 90 days) instead.
- Several FX swaps are 0 on both sides (EURUSD, GBPUSD, USDJPY, USDCHF, AUDUSD, USDCAD, GBPJPY, EURJPY) and gold, silver and Brent are 0/0. That may be a swap-free demo setting. It is recorded as read, not treated as the published swap schedule.
- XAUUSD is filed under `Pro\\Forex\\XAUUSD` on this server.
- Commission cannot be confirmed from `symbol_info`. The profile assumes Pro is spread-only.

No case was found where a published Standard contract size or minimum lot disagrees with the live Pro value.

## Pro feasibility at $500 and 1% risk

Computed with `scripts/feasibility.py` (D1 ATR14, budget $5). Costs are excluded because `spread_typical_published` is null; the observed median spread cost at the minimum lot is shown separately and is small relative to the $5 budget.

`Y` means the minimum lot fits the $5 budget before costs. Pro pass/fail matches public Standard on every instrument, because contract sizes and minimum lots match.

| Canonical | k=0.5 | k=1.0 | k=1.5 | Min-lot risk at k=1.0 | % of $500 | Sized volume at k=1.0 | Observed median spread cost at min lot |
| --- | --- | --- | --- | ---: | ---: | --- | ---: |
| EURUSD | Y | N | N | $6.73 | 1.35% | SKIP | $0.06 |
| GBPUSD | Y | N | N | $8.07 | 1.61% | SKIP | $0.07 |
| USDJPY | Y | Y | N | $4.26 | 0.85% | 0.01 | $0.04 |
| USDCHF | Y | N | N | $7.34 | 1.47% | SKIP | $0.10 |
| AUDUSD | Y | N | N | $5.91 | 1.18% | SKIP | $0.06 |
| NZDUSD | Y | Y | N | $4.47 | 0.89% | 0.01 | $0.10 |
| USDCAD | Y | N | N | $5.22 | 1.04% | SKIP | $0.07 |
| EURGBP | Y | Y | N | $3.77 | 0.75% | 0.01 | $0.12 |
| GBPJPY | Y | N | N | $8.12 | 1.62% | SKIP | $0.09 |
| EURJPY | Y | N | N | $5.82 | 1.16% | SKIP | $0.07 |
| AUDJPY | Y | N | N | $5.37 | 1.07% | SKIP | $0.05 |
| AUDCAD | Y | Y | N | $4.20 | 0.84% | 0.01 | $0.08 |
| GBPCHF | Y | N | N | $7.09 | 1.42% | SKIP | $0.12 |
| CHFJPY | Y | N | N | $6.79 | 1.36% | SKIP | $0.09 |
| NZDJPY | Y | Y | N | $4.30 | 0.86% | 0.01 | $0.06 |
| XAUUSD | N | N | N | $89.77 | 17.95% | SKIP | $0.17 |
| XAGUSD | N | N | N | $64.63 | 12.93% | SKIP | $0.90 |
| WTI | N | N | N | $27.78 | 5.56% | SKIP | $0.14 |
| BRENT | N | N | N | $29.21 | 5.84% | SKIP | $0.12 |
| NATGAS | N | N | N | $19.71 | 3.94% | SKIP | $0.60 |
| BTCUSD | N | N | N | $22.69 | 4.54% | SKIP | $0.04 |

Summary for a $500 Pro account at 1% risk:

- At a 1.0 ATR stop, only USDJPY, NZDUSD, EURGBP, AUDCAD and NZDJPY fit at the 0.01 minimum lot.
- At a 0.5 ATR stop, all 15 FX pairs fit, and none of gold, silver, WTI, Brent, natural gas or BTC fit.
- At a 1.5 ATR stop, no APEX instrument fits.
- Metals, energy and BTC are far above the budget even at 0.5 ATR. Standard Cent remains the account type that can size those instruments at $500, except NATGAS, which Cent does not offer and which still fails on Pro.

Reproduce:

```bash
cd research/brokers
python scripts/feasibility.py \
  --gate1-data /workspace/apex-research/data \
  --extra-data /workspace/apex-research/gate2/F-broker-profiles/data_extra \
  --profiles profiles \
  --output /tmp/feasibility_mt5.json
```
