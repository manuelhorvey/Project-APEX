# ADR-0007: Advanced Trade Management & Capital Protection Subsystem

- **Status:** Accepted by owner (2026-12-25)
- **Date:** 2026-12-25
- **Deciders:** Project APEX Owner, Engineering
- **Supersedes / Amends:** Amends ADR-0005 (`ALLOWED_IMPORTS` layer map to add `apex.trade_management` at Layer 4)

## Context

Phase 1 audit (`audit.md`) found that only 1 of 20 trade-management capabilities (initial stop-loss placement) was fully implemented in Project APEX. Post-entry position management (break-even, trailing stops, partial closes, multiple/dynamic targets, generic time/volatility/event exits, broker-side protection verification, and emergency response to unprotected positions) did not exist. Furthermore, `DefaultReconciler` did not treat a broker position with `stop_price == 0` as an unprotected emergency condition when local state was missing or out of sync.

The owner approved implementing an enterprise-grade `apex.trade_management` subsystem with the following binding decisions (2026-12-25):
1. Push and merge trade-management work into `develop` via standard PR + CI workflow.
2. **Emergency default for an unprotected or unverifiable position (paper/demo only for now):** attempt to re-place the protective stop; if it cannot be confirmed from a broker snapshot within a configurable short timeout/attempts, request immediate position flatten via the risk authority and halt new entries.
3. Account-level risk limits (1% risk per trade, max 4 positions, 2% open risk, 2.5% daily drawdown halt, 4% 5-day / 6% 20-day rolling drawdown breakers, 1:2.5 minimum entry R:R) remain unchanged.
4. Live execution remains hard-disabled (`ExecutionInterlock`); no live broker orders are permitted.

## Decision

### 1. Package & Layer Placement (ADR-0005 Amendment)

Introduce `src/apex/trade_management` at **Layer 4** (same tier as `apex.portfolio`):

- **May import (L0–L3):** `domain`, `config`, `observability`, `data`, `brokers`, `governance`, `strategies`, `regimes`.
- **Must NOT import:** `risk`, `execution`, `reconciliation`, `simulation`, `monitoring`, `cli`.
- Higher layers (`simulation`, `reconciliation`, `monitoring`, `cli`) may import `trade_management` strictly downward in the ADR-0005 DAG.
- During parallel Wave 2 integration (`feat/apex-integration`), new proposal/state/protection types live inside `apex.trade_management.types` with an explicit TODO to promote shared contract types to `apex.domain` once integration settles.

### 2. Authority Separation & Broker Truth

- `apex.trade_management` **proposes** modifications (`MOVE_STOP`, `MOVE_TARGET`, `PARTIAL_CLOSE`, `CLOSE`, or `NO_CHANGE`); it never approves or executes orders.
- All proposals are deterministic, causal (closed bars `<= t` only), idempotent (deterministic SHA-256 proposal IDs), and subject to strict invariants:
  - Never widen a stop beyond `initial_stop` or loosen relative to `confirmed_stop`.
  - Never increase position size.
  - Normalise prices to broker `tick_size`/`digits` and lots to `lot_step`/`min_lot`.
  - Respect broker `stops_level_price` and `freeze_level_price`; emit `NO_CHANGE` rather than loosening.
- **Broker snapshot truth:** a modification is never considered active until confirmed in a subsequent broker snapshot. Local state advances only upon broker confirmation.

### 3. Per-Position State Machine & Persistence

Each managed position follows an explicit persisted state machine:
`PENDING_PROTECTION → OPEN_INITIAL → BREAKEVEN → TRAILING → PARTIAL_TAKEN → CLOSING → CLOSED`, with transient/fault states `MODIFY_PENDING`, `UNPROTECTED`, `UNVERIFIED`, and `EMERGENCY`. State is persisted atomically with a SHA-256 integrity checksum for crash/restart recovery.

### 4. Research–Production Parity

Both `apex.simulation` and `research/gate3/harness/src/apexbt` invoke the exact same `TradeManagementPolicy` implementation. In `apexbt`, the hook defaults to `None` (OFF) so all existing Gate 3–3C research results reproduce bit-for-bit.

## Consequences

- **Positive:** Single source of truth for trade-management policies across research, simulation, and paper/live-ready architecture; deterministic audit trail; fail-closed emergency protection.
- **Negative / Residual Risk:** Until live/demo execution is explicitly approved by the owner, server-side broker stop placement is tested only against simulated brokers and failure-injection harnesses. Economic calendar integration is exposed via `EconomicCalendarProvider` protocol with no live calendar feed wired yet.

## Update 2026-12-31: default economic calendar

The calendar adapter is now wired into the runtime and CLI, and
`apex calendar refresh` creates a local snapshot from the public ForexFactory
weekly export. See [ADR-0011](0011-public-economic-calendar.md). Trade management
itself remains disabled by default.

## Update 2026-12-31: canonical Phase 3 evaluation

The canonical evaluation of the production trade-management rules
(`research/trade_management/reconciliation/RESULTS.md`) found no rule that beat
the initial-stop baseline under the adoption screen. This ADR's decision is
unchanged: trade management stays disabled by default
(`trade_management_enabled: false`).

## Update 2026-12-31: modification decisions through the risk authority

Modification proposals in the runtime pipeline are now evaluated by
`IndependentRiskAuthority.evaluate_modification` instead of a separate
`ModificationRiskGate` instance. The checks and signing are unchanged (same
key, same decisions). `ModificationRiskGate` remains available and is still the
default evaluator for the simulation harness and the `apexbt` hook unless an
authority is injected. Details:
`docs/engineering/trade-management.md`, section 7.
