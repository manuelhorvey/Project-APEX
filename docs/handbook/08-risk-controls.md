# 08 Risk Controls and Charter Limits

Status: **implemented** and **tested** in `apex.risk.IndependentRiskAuthority`. Owner limits are recorded in the [project charter](../project-charter.md) and [ADR-0008](../decisions/0008-restore-hard-rolling-drawdown-halts.md).

## Charter limits

| Limit | Value | Configuration key | Can configuration loosen it? |
| --- | --- | --- | --- |
| Risk per trade | 1% of equity | `risk.max_risk_per_trade_pct` | No (maximum 1.0) |
| Aggregate open risk | 2% of equity (4.5% to admit 1 min-lot exception) | `risk.max_aggregate_risk_pct` | No (maximum 2.0) |
| Minimum-lot exception cap | 3.5% of equity at broker min lot | `risk.min_lot_exception_max_risk_pct` | No (maximum 3.5; 0 disables) |
| Minimum-lot exception concurrency | 1 open account-wide | `risk.min_lot_exception_max_concurrent` | No (maximum 1; 0 disables) |
| Concurrent positions | 4 | `risk.max_concurrent_positions` | No (maximum 4) |
| Minimum reward-to-risk | 1 : 2.5 | `risk.min_reward_to_risk` | No (minimum 2.5) |
| Daily drawdown halt | 2.5% | `risk.daily_drawdown_halt_pct` | No (maximum 2.5) |
| Rolling 5-day drawdown halt | 4%, hard halt | `risk.rolling_5d_drawdown_halt_pct` | No (maximum 4.0) |
| Rolling 20-day drawdown halt | 6%, hard halt | `risk.rolling_20d_drawdown_halt_pct` | No (maximum 6.0) |
| Rolling drawdown action | `hard` only | `risk.rolling_drawdown_action` | No |

Configuration may tighten these limits. On Dec 31, 2026 at 08:33 GMT the owner decided "Restore the hard 4% / 6% halts", reversing the soft scaling introduced by PR #39.

On Dec 31, 2026 at 09:22 GMT the owner approved the **minimum-lot risk exception** ([ADR-0012](../decisions/0012-minimum-lot-risk-exception.md)): a single non-scalping trade may be admitted at broker `min_lot` when its risk is between 1% and 3.5% of equity (`APPROVED_MIN_LOT_EXCEPTION`). If `min_lot` risks more than 3.5%, it is rejected (`MIN_LOT_EXCEEDS_BUDGET`). Only one exception trade may be open account-wide; a second is rejected (`MIN_LOT_EXCEPTION_LIMIT_REACHED`). The exception trade counts fully toward aggregate open risk; admission allows `max(2%, exception_risk + other_open_risk <= 4.5%)`, while every other trade stays at 1% and the 2% standard aggregate cap. Hard 2.5% daily, 4% 5-day and 6% 20-day halts are unchanged. The exception never applies to scalping.

Other exposure settings with defaults: `max_currency_risk_pct` 1.5, `max_correlated_risk_pct` 1.5, `max_margin_utilization_pct` 50, `max_effective_leverage` 20, `max_clock_skew_seconds` 300, `daily_reset_hour_utc` 22, `require_target_for_rr` `False` in general settings. The scalping layer uses `charter_risk_limits()`, which sets the same charter values and `require_target_for_rr=True`.

Check the active limits:

```bash
uv run apex status --shadow-dir /workspace/apex-shadow --json
```

## Drawdown halts

- Daily drawdown of 2.5% or more halts new entries until the next trading-day reset (`daily_reset_hour_utc`, default 22 UTC).
- Rolling 5-day drawdown of 4% or more, or 20-day drawdown of 6% or more, halts evaluated order intents. As noted in ADR-0008, a rolling hard halt also halts closing intents; broker-side stops and the kill-switch flatten path are unchanged.
- These are owner limits. Do not override them; follow [incident-response.md](../runbooks/incident-response.md#breaker-trip).

## Position sizing

Runtime books size from `slot_risk_pct` (default 0.005, maximum 0.01). Portfolio sizing defaults to `equal_weight`; `inverse_volatility` and `risk_parity_erc` are opt-in shadow modes. Capital-aware sizing for small accounts is described in [10](10-horizons-and-capital-tiers.md).

## What prevents unauthorized or unapproved orders

1. **Risk decision required.** The OMS accepts an intent only with a verified HMAC-SHA256 `RiskDecision` from `IndependentRiskAuthority`. Decisions expire (`risk.max_decision_age_seconds`, default 300 s; cannot be disabled).
2. **Execution interlock.** `ExecutionInterlock` allows `LIVE_BROKER` mode only if `live_broker_enabled` is true, `owner_authorization_ref` is non-empty and non-read-only credentials are present. It defaults to `SIMULATED`.
3. **Pipeline refusal.** `ApexPipeline` refuses to start in `LIVE_BROKER` mode or with `live_broker_enabled` true.
4. **Live adapter skeleton.** `Mt5LiveBrokerAdapter` raises on submission; order routing is not implemented.
5. **Read-only bridge.** The MT5 bridge rejects `order_send`, `order_check` and `market_book*`.
6. **Scalping approval.** In the scalping layer, all six assessor agents must approve, there must be no mandatory veto, confidence must be at least 70, and the risk decision must be approved. Orders are submitted only in `SIMULATED` mode.
7. **Explicit closes.** `OrderIntent.reduce_only` marks close intents explicitly; an opposite-side order is not treated as a close unless flagged. A reduce-only close is matched to an open position by symbol and opposite side, and by broker ticket when the intent sets `reduce_position_id`. Strategy labels are not used, because broker snapshots can carry the MT5 comment (`apex:<id>`) instead of the strategy. The adapter maps that comment back to the originating order, intent and strategy when it opened the position. A close that matches no position, several positions without a ticket, or more lots than the position holds is rejected with `REDUCE_ONLY_NO_MATCHING_POSITION`, `REDUCE_ONLY_AMBIGUOUS_POSITION` or `REDUCE_ONLY_EXCEEDS_POSITION`, never `INVALID_STOP`. A halt blocks new risk, not risk reduction: an explicit reduce-only close of an existing opposite position is still evaluated and can be approved while the global kill switch is halted, during a daily (2.5%) or rolling (5-day 4%, 20-day 6%) drawdown halt, or while its strategy is suspended. Such closes are still signed and audited, and a close larger than the open position is rejected. Entries, and opposite-side orders without the reduce-only flag, stay vetoed while halted. Corrupted risk state and clock anomalies still halt every intent, closes included.
8. **Protection checks.** `DefaultReconciler` flags missing or non-positive stops as `UNPROTECTED_POSITION`. Trade management (default off) uses the owner default emergency policy: re-place the stop, otherwise flatten and halt new entries.

## Kill switches

See [06](06-start-stop-kill-switch.md#global-kill-switch-production-cli).

## Multi-book symbol netting and BTCUSD priority (Exness Pro demo)

The `exness_pro_demo_8book` profile (`src/apex/runtime/demo_profiles.py`, example [demo-exness-pro-436921728.yaml](examples/demo-exness-pro-436921728.yaml)) runs the Core-8 shadow books on Exness Pro at equal weight from live equity with trade management disabled (PR #61) and the USDJPY Asian ORB negative control excluded:

- **No-opposite-symbol guard (`allow_opposite_symbol_positions: false`):** MT5 demo 436921728 is a hedging account; APEX blocks any new entry whose side opposes an open position or a higher-priority same-cycle intent on the same symbol (`opposite_symbol_position_blocked`).
- **BTCUSD priority and per-symbol cap (`max_positions_per_symbol: 2`):** Five of the eight books trade `BTCUSD`. Entries are admitted in strict priority order (`T09_BTC_D1_CENT` > `T09_BTC_H4_CENT` > `T09_BTC_H1_CENT` > `P2_BTCUSD_ROC_H4_CENT` > `P3_BTCUSD_VOLEXP_H4_CENT`) up to at most 2 same-direction `BTCUSD` positions inside the shared 4-position portfolio ceiling.
- **Horizon tagging and scalping gate:** Every `OrderIntent` carries its canonical horizon (`SWING` for D1/H4/H1, `INTRADAY` for M15, `SCALPING` for M5/M1). The `SCALPING` horizon stays wired through `evaluate_scalping_horizon_gate` and remains vetoed while `research/scalping/evidence_registry.json` has zero approved pairs.
- **Exness Pro min-lot exception (ADR-0012):** In `environment: demo`, `EqualWeightPortfolioConstructor` proposes broker `min_lot` (0.01) for non-scalping books whose 1% risk floors below `min_lot` when `min_lot` risk is <= 3.5% of live equity and no other min-lot exception is open; `IndependentRiskAuthority` remains the sole approval authority.

## Manual (foreign) positions and breakeven stops (Exness Pro demo)

**Position ownership across cycles.** MT5 stores the order's idempotency comment (`apex:<client order id>`) on the position, not the strategy id. The demo supervisor starts a fresh process for every cycle, so the adapter recovers the owning strategy from the durable order audit log: the `apex:` broker comment is matched to the entry request recorded in `BROKER_CALL_BEFORE`, and the broker ticket is matched to the confirmed entry. If the broker dropped the comment, an empty comment is attributed to APEX only when the position carries the APEX magic number and its ticket matches an audited APEX entry. The magic number alone never identifies a strategy because all APEX books share it. Portfolio construction then treats the book as already holding the position (`position_already_open`) and proposes no duplicate entry. Manual positions, including ones whose stops APEX previously modified, remain foreign, and `foreign_positions: exclude_from_limits` still excludes them. Unknown `apex:` comments stay APEX-owned but unattributed. If the audit log needed for ownership cannot be read, fetching positions fails rather than treating APEX positions as unowned.

A broker position is **foreign** when APEX did not open it: its MT5 comment does not start with the APEX idempotency prefix `apex:` and its `strategy_id` is not a configured APEX strategy. Manual trades from the MT5 mobile app carry an empty comment and magic 0.

**Breakeven and profit-locking stops.** A broker SL exactly at entry, or beyond entry in the profit direction, is valid protection. The demo runner models such a position as `PROTECTED` (the real SL is kept as `confirmed_stop`; a synthetic loss-side `initial_stop` only satisfies the `ManagedPosition` invariant) and counts its open risk as 0, never negative. A position with SL 0 is still `UNPROTECTED`. If a broker position cannot be modeled at all, the cycle records a CRITICAL `POSITION_MODELING_FAILED` reconciliation finding and halts new entries instead of crashing.

**`demo_execution.foreign_positions`** (owner decision, 2026-12-31 12:01 GMT):

- `count_toward_limits` (default): legacy behaviour. Foreign positions are CRITICAL `GHOST_BROKER_POSITION` findings, count toward the 4-position, per-symbol, opposite-side and 2% aggregate open-risk limits, and the ADR-0007 emergency loop may try to re-place their stop.
- `exclude_from_limits`: foreign positions are left out of APEX's max-4 concurrent positions, `max_positions_per_symbol`, the no-opposite-symbol guard, the min-lot exception count and the 2% aggregate open-risk budget, so APEX trades its own budget alongside them. A foreign position with a valid SL at any level (including breakeven or profit-locking) is recorded as an INFO `FOREIGN_POSITION_PROTECTED` finding and does not halt. A foreign position with no SL is a CRITICAL `UNPROTECTED_POSITION` finding and halts new entries; this is also checked before entries are submitted, so clearing the halt while such a position is open re-halts before any order. APEX never modifies or closes foreign positions in this mode. Foreign positions stay listed in `status.json` `open_positions` (with `"foreign": true`) and in the runner log.

**`demo_execution.foreign_unprotected_action`** (owner decision, 2026-12-31 12:33 GMT, `owner-chat-2026-12-31T12:33Z-foreign-unprotected-warn-only`):

- `halt` (default): unchanged behaviour. With `foreign_positions: exclude_from_limits`, a foreign position with no SL is a CRITICAL `UNPROTECTED_POSITION` finding that halts new entries, and the pre-entry check re-halts if an operator clears the halt while it is still open.
- `warn`: only effective together with `foreign_positions: exclude_from_limits`. A foreign position with no SL is recorded as a WARNING `FOREIGN_POSITION_UNPROTECTED` reconciliation finding instead. The finding is logged at WARNING, each such position is written to `alerts.jsonl` as a WARNING alert with category `foreign_position_unprotected`, and `status.json` lists it under `foreign_unprotected_warnings` (with `foreign_unprotected_action` showing the setting). It does not halt and does not block entries, including the pre-entry check. A WARNING finding makes `reconciliation_ok` false in `status.json` without halting.

In both settings, an APEX position without an SL is still a CRITICAL `unprotected_position` alert and follows the ADR-0007 emergency re-protect / flatten-and-halt logic exactly as before. APEX never modifies or closes foreign positions. The setting has no effect when `foreign_positions` is `count_toward_limits`.

Account-level breakers are unchanged in both modes: they use total account equity, including manual trades (2.5% daily, 5-day 4%, 20-day 6%). No risk limit value changes.
