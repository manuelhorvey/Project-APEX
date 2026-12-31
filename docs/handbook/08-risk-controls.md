# 08 Risk Controls and Charter Limits

Status: **implemented** and **tested** in `apex.risk.IndependentRiskAuthority`. Owner limits are recorded in the [project charter](../project-charter.md) and [ADR-0008](../decisions/0008-restore-hard-rolling-drawdown-halts.md).

## Charter limits

| Limit | Value | Configuration key | Can configuration loosen it? |
| --- | --- | --- | --- |
| Risk per trade | 1% of equity | `risk.max_risk_per_trade_pct` | No (maximum 1.0) |
| Aggregate open risk | 2% of equity | `risk.max_aggregate_risk_pct` | No (maximum 2.0) |
| Concurrent positions | 4 | `risk.max_concurrent_positions` | No (maximum 4) |
| Minimum reward-to-risk | 1 : 2.5 | `risk.min_reward_to_risk` | No (minimum 2.5) |
| Daily drawdown halt | 2.5% | `risk.daily_drawdown_halt_pct` | No (maximum 2.5) |
| Rolling 5-day drawdown halt | 4%, hard halt | `risk.rolling_5d_drawdown_halt_pct` | No (maximum 4.0) |
| Rolling 20-day drawdown halt | 6%, hard halt | `risk.rolling_20d_drawdown_halt_pct` | No (maximum 6.0) |
| Rolling drawdown action | `hard` only | `risk.rolling_drawdown_action` | No |

Configuration may tighten these limits. On Dec 31, 2026 at 08:33 GMT the owner decided "Restore the hard 4% / 6% halts", reversing the soft scaling introduced by PR #39.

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
7. **Explicit closes.** `OrderIntent.reduce_only` marks close intents explicitly; an opposite-side order is not treated as a close unless flagged.
8. **Protection checks.** `DefaultReconciler` flags missing or non-positive stops as `UNPROTECTED_POSITION`. Trade management (default off) uses the owner default emergency policy: re-place the stop, otherwise flatten and halt new entries.

## Kill switches

See [06](06-start-stop-kill-switch.md#global-kill-switch-production-cli).
