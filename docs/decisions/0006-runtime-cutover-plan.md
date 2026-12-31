# ADR-0006: Cut over from research/live (apexlive) to the src/apex runtime, gated on dual-run parity

- Status: Proposed
- Date: 2026-12-31
- Deciders: Repository owner (approval pending)

## Context

Engine 02 (`research/live`, package `apexlive`) is the running paper shadow. Since PR #21, `src/apex/runtime` (`ApexPipeline`, `apex run-shadow`, `apex replay`) is a parallel production runtime. PR #28 added a read-only dual-run harness (`research/dual_run`) that compares the runtime with `apexbt` and `apexlive`. PRs #36 and #38 fixed ghost simulated positions, JPY conversion, fill-driven PnL and calendar gating found by those comparisons.

No 2025-to-present dual-run result comparing `apex.runtime` with `apexlive` is committed. The readiness audits still conclude that live-trading readiness has failed and that the system should stay in paper shadow with execution locked.

## Decision (proposed)

Keep `apexlive` as the operational paper shadow until `apex.runtime` demonstrates dual-run parity. Cut over only when all of these gates hold:

1. **Committed parity evidence.** A dual-run of all live shadow books from 2025-01-01 to the latest available bar is committed with input hashes, using `research/dual_run`. Per-bar causal signal directions match, and any difference in approved entries, risk vetoes or equity is explained and accepted by the owner.
2. **Prospective shadow agreement.** `apex.runtime` runs in shadow beside `apexlive` on the same read-only feeds for an owner-agreed period, with no unexplained decision divergence.
3. **Safety invariants unchanged.** Charter risk limits stay hard ceilings (ADR-0008). The execution interlock stays hard-locked. Live order sending stays disabled. Cut-over does not authorize any order placement.
4. **Operations.** Runbooks, heartbeat, ledger anchoring and drift monitoring cover the runtime. `DriftMonitor` is not currently invoked by `ApexPipeline`; either wire it or document the separate drift process before cut-over.
5. **Owner approval.** The owner approves the cut-over explicitly. Promotion of `develop` to `main` remains a separate owner decision.

Until then, `apex.runtime` remains shadow-only, and `apexlive` remains the reference engine.

## Consequences

- `research/live` is not removed or modified by this proposal.
- Parity gaps block cut-over rather than being waived silently.
- The historical branch `feat/apex-integration` is not part of the cut-over path. Its runtime content landed through PR #21.

## References

- [ADR-0004](0004-live-shadow-architecture.md), [ADR-0005](0005-production-package-architecture.md), [ADR-0008](0008-restore-hard-rolling-drawdown-halts.md)
- [Capabilities matrix](../status/CAPABILITIES.md)
