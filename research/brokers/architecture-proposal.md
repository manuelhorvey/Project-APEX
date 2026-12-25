# Proposal for a future ADR — Broker-agnostic instrument and feasibility layer

Status: proposal (Gate 2 research). Captured in this repository as [ADR-0003](../../docs/decisions/0003-broker-agnostic-broker-profiles.md), whose status is Proposed. Not an accepted decision.

## Context

The owner requires APEX to work with any MT5 broker. Gate 2 showed that feasibility at $500 / 1% depends on broker-specific contract sizes and minimum volumes: Exness oil is 1,000 bbl/lot with min 0.01, IC Markets oil is 100 bbl with min 0.5, Exness silver is 5,000 oz while IC silver is 1,000 oz, and cent symbols are 1/100 size with balances in cents. Hard-coded instrument rules would be wrong for at least one broker.

## Proposed decision

1. **Profile loader.** At startup (and on reconnect or daily), build a `BrokerProfile` from `account_info()` and `symbol_info()` for each resolved symbol, record `snapshot_time_utc`, and validate it (schema section 6). Public-documentation profiles may seed research and backtests but are marked non-authoritative and must be reconciled with a live snapshot before trading.
2. **Symbol mapper.** Resolve APEX canonical names to broker symbols through explicit profile maps, suffix/prefix rules and an alias table; unresolved instruments are excluded and reported. Strategies, data and reports use canonical names only.
3. **Currency normaliser.** Track display currency and `account_currency_unit_factor`; perform all risk comparisons in display currency; convert to base currency only for reporting.
4. **Feasibility gate in the risk engine.** Before sizing, apply: offered → min-lot risk + round-trip cost ≤ budget → stop ≥ stops level → size = floor to volume step → skip if below volume_min. Output a reason code (NOT_OFFERED, MIN_LOT_RISK_EXCEEDS_BUDGET, STOP_BELOW_STOPS_LEVEL, BELOW_VOLUME_MIN, PROFILE_INCOMPLETE).
5. **Fail closed.** Missing sizing fields block the instrument; no defaults such as "contract 100,000" or "min lot 0.01".
6. **Feasible-universe report.** Each profile produces its own tradeable universe per stop horizon, so Gate 3 tests can be run per broker profile without changing strategy code.

## Consequences

- Adding a broker means loading its profile, not writing code.
- Backtests must use the profile of the broker they simulate, including cent scaling and costs.
- Profile snapshots should be stored with experiment records for reproducibility.
