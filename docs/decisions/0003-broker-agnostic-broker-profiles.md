# ADR-0003: Broker-agnostic broker profiles

- **Status:** Accepted
- **Date:** 2026-12-25
- **Deciders:** Repository owner (manuelhorvey)

## Context

The repository owner decided that Project APEX must work with any MT5 broker, not one named broker. Instrument rules differ between brokers and account types. Gate 2 found that whether an instrument can be traded within the owner's limits ($500 equity, 1% risk per trade, so a $5 budget) depends on broker-specific contract sizes and minimum volumes:

- Exness oil is 1,000 barrels per lot with a minimum of 0.01 lot; IC Markets oil is 100 barrels per lot with a minimum of 0.5 lot.
- Exness silver is 5,000 oz per lot; IC Markets silver is 1,000 oz per lot.
- Cent-account symbols are 1/100 of the standard contract size, and balances are displayed in cents.
- On the example standard accounts, most instruments exceed the $5 budget at the minimum lot for a stop of one daily ATR. On the Exness Standard Cent example, the offered instruments fit, while natural gas is not offered on that account type.

Hard-coded instrument rules would therefore be wrong for at least one broker. The supporting research is in [`research/brokers/`](../../research/brokers/): the [profile schema](../../research/brokers/broker-profile-schema.md), the [feasibility method](../../research/brokers/feasibility-method.md), the [results](../../research/brokers/feasibility.md), the [example profiles](../../research/brokers/profiles/) and the [architecture proposal](../../research/brokers/architecture-proposal.md).

## Decision

Decision:

1. **Profile loader.** Build a broker profile from the connected MT5 terminal (`account_info()` and `symbol_info()` for each resolved symbol), record the snapshot time, and validate it against the schema. Profiles typed from public broker documentation may seed research and backtests, but they are marked non-authoritative and must be reconciled with a live snapshot before any order.
2. **Symbol mapper.** Resolve APEX canonical instrument names to broker symbols through explicit profile maps, suffix and prefix rules, and an alias table. Unresolved instruments are excluded and reported. Strategies, data and reports use canonical names only.
3. **Cent and currency handling.** Track the display currency and an account-currency unit factor (100 for cent accounts). Perform all risk comparisons in the account's display currency, and convert to the base currency only for reporting.
4. **Feasibility gate.** Before sizing, check in order: the instrument is offered; minimum-lot stop risk plus round-trip cost is within the risk budget; the stop is at least the broker's stops level; the size rounded down to the volume step is at least the minimum volume. Each rejection carries a reason code: `NOT_OFFERED`, `MIN_LOT_RISK_EXCEEDS_BUDGET`, `STOP_BELOW_STOPS_LEVEL`, `BELOW_VOLUME_MIN` or `PROFILE_INCOMPLETE`.
5. **Fail closed.** If a field needed for sizing is missing, block the instrument. Do not assume defaults such as a contract size of 100,000 or a minimum lot of 0.01.
6. **Per-profile universe.** Each profile produces its own tradeable universe for each stop horizon, so later tests can be run per broker profile without changing strategy code.

This ADR records a design decision. It does not authorize trading. The profile layer is implemented in `apexbt.broker` and used by the harness and the shadow engine; live MT5 snapshots are read through the read-only market-data connection.

## Consequences

- Adding a broker means loading its profile, not writing broker-specific code.
- Backtests must use the profile of the broker they simulate, including cent scaling and costs.
- Profile snapshots should be stored with experiment records for reproducibility.
- Instruments that a given account cannot trade within the risk limits are skipped and reported with a reason, rather than traded above the limit.
- Some fields (for example volume step, stops level and tick value for some brokers) are only available from a live MT5 snapshot, so feasibility results from documentation profiles remain provisional.

## Alternatives considered

- **Hard-code one broker's contract specifications.** Simpler at first, but wrong for other brokers and account types, and contrary to the owner's requirement that APEX work with any broker.
- **Ask the owner to configure instrument rules manually per broker.** Possible, but error-prone and duplicates information MT5 already provides through `symbol_info()`.

## Decision log

| Date | Event |
| --- | --- |
| 2026-12-25 | ADR drafted as Proposed, based on the Gate 2 broker-profile research. |
| 2026-12-25 | Profile loader, fail-closed sizing fields and cent handling implemented in the Gate 3 harness (`apexbt.broker`, PR #2) and reused by the live shadow engine (PR #3). Exness Pro profile exported from live MT5 specs (PR #7). |
| 2026-12-25 | Status set to Accepted because the implementation is merged and in use. No separate owner sign-off of this ADR document is recorded in the repository. |
