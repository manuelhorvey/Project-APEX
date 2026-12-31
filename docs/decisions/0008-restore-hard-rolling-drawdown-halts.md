# ADR-0008: Restore Hard Rolling Drawdown Halts and Enforce Charter Risk Ceilings

- **Status:** Accepted by owner (2026-12-31, 08:33 GMT)
- **Date:** 2026-12-31
- **Deciders:** Project APEX Owner (manuelhorvey)
- **Supersedes / Amends:** Reverses the default and behaviour introduced by PR #39. Leaves the ADR-0006 cut-over slot unchanged.

## Context

On 2026-12-25 the owner approved rolling drawdown breakers that halt new entries after a 4% drawdown over 5 days or a 6% drawdown over 20 days. PR #39 changed the defaults in `src/apex` to non-halting 0.5x soft scaling at 5-day 6% and 20-day 8%, while the project charter retained the original limits. The Phase 8 audit finding P8-M2 also recorded that configuration could loosen the charter's risk limits.

## Decision

On 2026-12-31 at 08:33 GMT the owner decided: **"Restore the hard 4% / 6% halts"**.

1. Rolling drawdown breakers default to hard halts: 5-day 4% and 20-day 6%.
2. The charter risk limits are hard ceilings in `src/apex` configuration:
   - risk per trade: at most 1%;
   - aggregate open risk: at most 2%;
   - concurrent positions: at most 4;
   - minimum reward-to-risk: at least 1:2.5;
   - daily drawdown halt: at most 2.5%;
   - rolling 5-day drawdown halt: at most 4%;
   - rolling 20-day drawdown halt: at most 6%;
   - rolling drawdown action: `hard` only.
3. Configuration may tighten these limits. A less restrictive configuration, including non-hard soft scaling, is rejected. `IndependentRiskAuthority` revalidates the limits when it is constructed.

## Consequences

- Configurations saved with the PR #39 values must be changed before they will load.
- As before PR #39, a rolling hard halt causes the risk authority to halt evaluated order intents, including closing intents. Broker-side stops and the existing kill-switch flatten path are unchanged.
- Low-level legacy soft-scaling code and historical throttle reason codes remain so that existing ledger records can still be read; production configuration cannot select that mode.
- Live and demo broker execution remain hard-disabled. The reference engines under `research/` are unchanged and already use the hard 4% / 6% halts.
