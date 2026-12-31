# ADR-0009: Autonomous Multi-Agent Scalping Decision Layer

- **Status:** Accepted (Observation Mode Default; Live/Demo Execution Hard-Disabled)
- **Date:** 2026-12-31
- **Authors:** Project APEX Engineering

## Context

The Autonomous Multi-Agent Scalping Mission requires continuous pulse scanning across
broker-supported instruments (FX majors/crosses, metals, commodities, crypto, and
eligible indices), spread/commission/slippage-adjusted expectancy, dynamic opportunity
ranking, a seven-agent independent trade approval architecture, per-strategy kill
switches, operational circuit breakers, and broker-side order/position/stop-loss
verification.

Project APEX already provides an institutional-grade execution and safety foundation:
- `apex.risk.IndependentRiskAuthority` (HMAC-signed decisions, owner-ratified limits)
- `apex.execution.DefaultOrderManagementSystem` & `ExecutionInterlock`
- `apex.simulation.LocalSimulatedBrokerAdapter` (WP-10 realistic execution simulator)
- `apex.reconciliation.DefaultReconciler`
- `apex.trade_management.ProtectionVerifierAdapter` & `EmergencyProtectionController`
- `apex.runtime.hygiene` (PR #40 spread caps & rollover blackout) and `apex.runtime.calendar` (PR #38 economic calendar gate)

Building a parallel execution system would fragment risk authority and weaken safety
invariants.

## Decision

We implement `src/apex/scalping/` as a Layer 6 decision subpackage integrated directly
on top of `src/apex`:

1. **No Parallel Execution System:** All approved intents route exclusively through
   `DefaultOrderManagementSystem` with HMAC-verified `RiskDecision` proofs from
   `IndependentRiskAuthority`. `ExecutionInterlock` remains hard-disabled
   (`live_broker_enabled=False`).
2. **Owner-Ratified Charter Risk Limits:** `charter_risk_limits()` explicitly enforces
   1% risk/trade, min 1:2.5 R:R (`require_target_for_rr=True`), max 4 concurrent
   positions, 2% aggregate open risk, 2.5% daily DD halt, and hard 5-day 4.0% / 20-day
   6.0% rolling drawdown breakers.
3. **Explicit Reduce-Only Closes:** To prevent accidental implicit netting (PR #38),
   `RiskManagementAgent` vetoes new entry intents on any symbol with an open
   opposite-side position; exits use `build_reduce_only_close_intent()`.
4. **Genuine Multi-Agent Independence:** Six assessors (Market Intelligence, Strategy
   Specialist, Quantitative Validation, Execution Intelligence, Risk Authority, and
   Adversarial Reviewer) consume disjoint feature subsets and record `feature_inputs`
   on every `AgentAssessment`. Agent 7 (`FinalApprovalCoordinator`) enforces all
   mandatory approvals, separates `confidence_score` (0-100) from `mandatory_vetoes`,
   and tracks empirical verdict agreement, Pearson score correlation, and feature overlap
   via `AgentCorrelationTracker`.
5. **Statistical Honesty (Fail-Closed):** `QuantitativeValidationAgent` rejects any
   strategy+symbol pair lacking statistically valid out-of-sample evidence (minimum OOS
   trades, DSR >= 0.95, profit factor > 1.0, positive post-cost expectancy). `NO TRADE`
   is an explicit valid outcome.
6. **Hygiene & Calendar Reuse:** Reuses `apex.runtime.hygiene` spread caps and rollover
   blackouts on actual live bid/ask quotes (never profile fallbacks) and requires a
   configured, fresh `CalendarProvider` snapshot.
7. **Protection & Emergency Policy:** Delegates broker-side stop-loss verification to
   `ProtectionVerifierAdapter` and `EmergencyProtectionController` (owner default:
   re-place protective stop, else flatten and halt new entries).

8. **Multi-Horizon Portfolio Integration:** Scalping is implemented as an additional
   TradingHorizon.SCALPING horizon alongside SWING (D1/H4/H1) and INTRADAY (M15)
   inside the **same** PortfolioState and IndependentRiskAuthority (shared 4
   concurrent positions, shared 2% aggregate open risk, and cross-horizon conflict
   prevention on the same symbol). Intents carry an explicit horizon:SCALPING tag
   and per-horizon budget hook (HorizonBudgetConfig). Live risk allocation stays at
   the evidence-backed EqualWeightHorizonAllocator; AdaptiveHorizonChallenger
   runs strictly as a zero-authority shadow challenger (is_shadow_only=True) until
   it beats equal weight prospectively.


9. **Versioned, Hash-Verified Evidence Registry (`apex.scalping.evidence`):**
   `QuantitativeValidationAgent.from_registry_file()` loads the versioned,
   SHA-256-verified registry (`research/scalping/evidence_registry.json`).
   Only `(strategy_id, symbol)` pairs passing all pre-registered walk-forward
   criteria (OOS trades >= 30, OOS net expectancy > 0, PF > 1.0, cumulative
   DSR >= 0.95, CSCV PBO < 0.50, and >= 50% min-lot feasibility at the target
   account size) are admitted. Missing, malformed, or tampered registries
   fail closed (`QUANT_EVIDENCE_REGISTRY_MISSING` /
   `QUANT_EVIDENCE_REGISTRY_INVALID`). As of the 2026-12-31 4-fold
   walk-forward evaluation (85 pairs, 765 study / 42,765 cumulative trials),
   **0 pairs passed**, so the committed registry holds 0 approved pairs and
   all scalping setups remain vetoed (**NO TRADE**).

## Consequences

- `src/apex/scalping` is registered in `tests/unit/test_architecture_boundaries.py`.
- Live/demo order submission remains physically impossible until all 10 items of Section
  12 pass, OOS scalping edge is validated, and the owner explicitly authorizes demo
  enablement.

## Update 2026-12-31: default economic calendar

[ADR-0011](0011-public-economic-calendar.md) makes `ExecutionIntelligenceAgent`
read the shared default calendar snapshot when no provider is supplied. Missing,
stale or invalid snapshots still veto entries.
