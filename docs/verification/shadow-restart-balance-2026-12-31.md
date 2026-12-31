# Paper shadow restart balance incident — 2026-12-31

All times are UTC/GMT. This concerns the paper-only `apexlive` shadow service.
The ledger hash chains remained valid: the incorrect values were newly appended records,
not modifications of earlier records.

## Causes

On startup, `ShadowService._bootstrap_runtime` rebuilt each paper book from a fresh engine.

1. **Lost entry blocks.** Polling passed data-quality, kill-switch and suspension blocks to the
   engine and saved them in `blocked_reason_codes`. Restart replay did not pass those saved
   blocks, so it silently simulated trades that had originally been blocked.
2. **Truncated warmup.** Startup fetched only the most recent `warmup_bars + 10` bars. As the
   book aged, fewer of those bars preceded its first decision, which changed indicator-dependent
   signals.

Offline replay of the stored bars reproduced each observed balance exactly.

- `P3_USDJPY_ORBLON_M15_CENT_DSTFIX_BRK20`: three previously blocked entries on Dec 28, 29
  and 30 (signal records 51, 145, 257) were simulated. Their results were −$4.894902,
  −$0.283728 and −$4.741706, totalling −$9.920336. Daily drawdown was 0% because all three
  simulated trades had closed on earlier days.
- `P3_USDJPY_ORBASIA_M15_STD`: the blocked entry signal at record 38 (Dec 28 06:45) was
  simulated and closed at +$0.472806. The legitimate Dec 31 position remained open.
- `T09_BTC_H1_CENT`: only 283 warmup bars remained before the first decision, compared with
  429 initially. The 384-bar channel strategy therefore missed its original trades. The reset
  happened at the 14:31 restart and first appeared in the ledger at 15:01, when the next hourly
  bar was processed.

At 16:00–16:01, three further books wrote similarly incorrect balances when their H4 bars
closed: gold H4, BTC ROC H4 and BTC T09 H4. Replay also shows a divergent position in BTC D1,
which will appear at its next daily decision unless the fixed code is deployed first.

## Reconstructed balances

Snapshot at 16:01 UTC. Each book started at $500. Correct balance is the initial balance plus
recorded closed-trade net PnL and swaps on positions still open. Net PnL on a closed trade
already includes that trade's swaps.

| Book | Ledger balance | Correct balance | Proposed adjustment |
|---|---:|---:|---:|
| P3_USDJPY_ORBLON_M15_CENT_DSTFIX_BRK20 | 490.079664 | 500.000000 | +9.920336 |
| P3_USDJPY_ORBASIA_M15_STD | 500.472806 | 500.000000 | −0.472806 |
| T09_BTC_H1_CENT | 500.000000 | 496.271466 | −3.728534 |
| P1_XAUUSD_T09_H4_CENT | 499.947683 | 500.000000 | +0.052317 |
| P2_BTCUSD_ROC_H4_CENT | 498.757130 | 497.439131 | −1.317999 |
| T09_BTC_H4_CENT | 497.183714 | 497.850973 | +0.667259 |
| T09_BTC_D1_CENT | 499.989974 (not yet rewritten) | 499.989974 | 0; restore recorded position |

T09_BTC_H1_CENT: $500.000000 − $3.710578 (first trade, including its swap) − $0.005997
− $0.005934 − $0.006025 (swaps on the second, still-open trade) = $496.271466.

## Proposed correction

No existing ledger entry has been rewritten. After backing up the ledgers and bars and deploying
the fix, append one `balance_adjustment` audit event to each affected ledger using
`HashChainLedger.append_event`. Include the observed balance, corrected balance, adjustment,
reason and the ledger head used for the calculation. Recompute the values at deployment time.

The adjustment is an audit record only. The fixed service rebuilds the correct state from the
recorded decisions and full warmup, so the adjustment must not also be applied to the engine
balance.

## Deployment consideration

The production shadow checkout (`7254cb4`) is older than `develop`. Current `develop` also
changes the default BTC swap calculation
([cost-model changes](../../research/gate3/harness/COST_MODEL_CHANGES.md)). Replaying the same
BTC H1 history on `develop` gives $496.308322 instead of $496.271466. Applying only the
`research/live/src/apexlive/runner.py` fix to the production shadow checkout restored all nine
books to their recorded accounting in an offline copy. A full upgrade needs a separate review of
the swap change.

## Demo runner

The MT5 demo runner uses the separate `apex.runtime` pipeline and obtains account state from the
broker. Its checkout contains a copy of the older shadow files but does not run them for demo
trading. At the time of investigation, none of its portfolio cycles contained an order, intent or
fill, so this incident did not change its accounting.
