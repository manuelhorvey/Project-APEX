# ADR-0011: Public economic calendar as the default entry gate

- **Status:** Accepted (2026-12-31)
- **Amends:** ADR-0007 and ADR-0009 calendar wiring

## Context

The existing economic-calendar adapter and entry gates were disabled by default.
Scalping rejected every setup because no calendar was configured. APEX needs a
real, fresh calendar without adding a paid service or API credentials.

## Decision

1. Use ForexFactory's free public current-week JSON export for local use.
2. Separate downloading from decision-making: `apex calendar refresh` and a
   standalone loop write an atomic, hashed local snapshot; runtime and scalping
   only read it.
3. Cache downloads for four hours and enforce at least one hour between attempts.
4. Make the shared snapshot the default for `RuntimeConfig` and
   `ExecutionIntelligenceAgent`, with a configurable 24-hour maximum age.
5. Block entries when the snapshot is missing, corrupt, stale or does not cover
   the current week, and during high-impact events and US non-farm payrolls.
6. Preserve historical replay when it has no archived calendar, and allow an
   explicit `calendar.enabled: false` opt-out.

## Consequences

- New runtime deployments must start the calendar refresh loop before taking
  entries. If it is not started, entries fail closed.
- Existing shadow configurations without a calendar now require one.
- The source covers only the current week and provides no availability guarantee.
  Trading is blocked briefly around the weekly rollover if the new week has not
  been downloaded.
- Downloaded data stays local and is not committed.
- No execution interlock or risk limit changes.
