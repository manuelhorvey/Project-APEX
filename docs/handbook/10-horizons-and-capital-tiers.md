# 10 Horizons and Capital Tiers

Status: horizons and allocators are **implemented** and **tested** ([ADR-0009](../decisions/0009-autonomous-scalping-layer.md)). Capital-aware sizing (`size_position_from_equity()`) is **wired** into both `PulseScanner.scan()` and `ScalpingExecutionPipeline._build_intent()` ([ADR-0010](../decisions/0010-capital-aware-sizing-and-equity-tiers.md)). Equity-tier policy (`EquityTierPolicy`) is implemented and tested as a library function; neither is invoked by a CLI command yet.

## Horizons

`TradingHorizon` defines `SWING` (D1/H4/H1 books), `INTRADAY` (M15 books) and `SCALPING`. They share one portfolio and one risk authority: the same 4 concurrent positions and 2% aggregate open risk. `HorizonBudgetConfig` caps each horizon's aggregate risk at 1.0% by default, bounded by the 2% total.

`EqualWeightHorizonAllocator` is the authoritative allocator. `AdaptiveHorizonChallenger` is shadow-only (`is_shadow_only=True`) and has no authority until it beats equal weighting on prospective data. In earlier selection research, equal weighting matched or beat the adaptive methods tested.

The live paper shadow books today are BTCUSD on D1, H4 and H1, NZDJPY and XAUUSD on H4, BTCUSD challengers on H4, USDJPY M15 opening-range breakouts, and the equal-weight portfolio. See the [live shadow runbook](../../research/live/README.md).

## Capital-aware sizing

`size_position_from_equity()` computes lots from live equity, stop distance, `tick_size`, `tick_value_usd`, `min_lot`, `lot_step` and the account contract scale (1.0 for Standard and Pro, 0.01 for Standard Cent). Leverage and free margin are never used as a risk cap. Lots are rounded down to `lot_step`. If the minimum lot would risk more than 1% of equity, the result is infeasible (`MIN_LOT_EXCEEDS_RISK`) and the trade is skipped, never rounded up. There is no martingale or recovery sizing.

`PulseScanner.scan(..., equity_usd=..., sizing_specs=...)` uses this to exclude infeasible symbols before generating setups.

`ScalpingExecutionPipeline` passes live equity and per-symbol `SymbolSizingSpec` (derived from `MarketSnapshot` economics when not supplied explicitly) to `PulseScanner.scan()`, and sizes every `OrderIntent` via `size_position_from_equity()`. When a symbol's minimum lot exceeds the 1% risk budget, the pipeline skips the trade (`MIN_LOT_EXCEEDS_RISK`) and writes a `SCALPING_SIZING_SKIPPED` audit event instead of rounding up to `0.01` lots. The risk authority also independently enforces the 1% limit.

## Equity tiers

`EquityTierPolicy` unlocks horizons as equity grows, with hysteresis to avoid flapping:

| Account type | MICRO | GROWTH | FULL_MULTI_HORIZON |
| --- | --- | --- | --- |
| Standard / Pro | below 250 USD: SCALPING + INTRADAY | promote at 250 USD or more, demote below 200 USD: adds SWING | promote at 1,000 USD or more, demote below 850 USD |
| Standard Cent | scaled thresholds | promote 25 USD, demote 20 USD | promote 50 USD, demote 40 USD |

Equity at or below zero, or non-finite, resets the tier to MICRO. GROWTH and FULL both enable SCALPING, INTRADAY and SWING.

### Minimum-lot risk exception (non-scalping only)

Per the Dec 31, 2026 (09:22 GMT) owner ruling ([ADR-0012](../decisions/0012-minimum-lot-risk-exception.md)), non-scalping trades may opt into a bounded minimum-lot risk exception (`risk.min_lot_exception_max_risk_pct <= 3.5`, `risk.min_lot_exception_max_concurrent <= 1`). When broker `min_lot` risks between 1% and 3.5% of equity, at most one such position may be open account-wide, counting fully toward aggregate open risk (admission cap `max(2%, exception_risk + other_open_risk <= 4.5%)`). Minimum-lot risk above 3.5% is always skipped (`MIN_LOT_EXCEEDS_RISK` / `MIN_LOT_EXCEEDS_BUDGET`). Scalping is strictly excluded (`allow_min_lot_exception=False` default).

### Live Exness Pro feasibility snapshots

- **USD 504.31 Exness Pro (current demo balance, GROWTH tier, 1% = USD 5.04):** 39 of 41 symbols fit an M15 stop at 1% risk (only `XAUUSD` and `XAGUSD` exceed 1%) and 30 of 41 fit an H4 swing stop at 1% risk; under the 3.5% minimum-lot exception (USD 17.65 cap), a single `XAUUSD` H4 trade (~3.4%) is admissible while oil D1 (~4.6%–5.2%) remains skipped.
- **USD 54.31 Exness Pro (prior reference balance, MICRO tier, 1% = USD 0.54):** 9 of 41 symbols fit an M15 stop at 1% risk and 0 of 41 fit an H4 swing stop.
- **USD 50.00 Exness Standard Cent (recommendation only):** 41 of 41 symbols fit M15 and 40 of 41 fit H4 swing at 1% risk.

These are point-in-time measurements recorded in [ADR-0010](../decisions/0010-capital-aware-sizing-and-equity-tiers.md) and [ADR-0012](../decisions/0012-minimum-lot-risk-exception.md), not guarantees. As reported later on 2026-12-31, the Exness Pro demo balance is now 504.31 USD; see [capabilities](../status/CAPABILITIES.md).
