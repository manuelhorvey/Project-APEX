# Architecture decision records

Project APEX records significant decisions as Architecture Decision Records (ADRs) in this directory. See [ADR-0001](0001-record-architecture-decisions.md).

| ADR | Title | Status |
| --- | --- | --- |
| [0001](0001-record-architecture-decisions.md) | Record architecture decisions | Accepted |
| [0002](0002-python-tooling.md) | Python tooling | Accepted |
| [0003](0003-broker-agnostic-broker-profiles.md) | Broker-agnostic broker profiles | Accepted |
| [0004](0004-live-shadow-architecture.md) | Engine 02 live shadow architecture | Accepted |
| [0005](0005-production-package-architecture.md) | Production package architecture (`src/apex`) | Accepted |
| [0006](0006-runtime-cutover-plan.md) | Cut over from research/live (apexlive) to the src/apex runtime, gated on dual-run parity | Proposed (2026-12-31) |
| [0007](0007-trade-management.md) | Advanced trade management and capital protection | Accepted |
| [0008](0008-restore-hard-rolling-drawdown-halts.md) | Restore hard rolling drawdown halts and enforce charter risk ceilings | Accepted (2026-12-31) |

## ADR-0006

Slot `0006` holds the proposed cut-over plan from `research/live` (`apexlive`) to the `src/apex` runtime, gated on dual-run parity. Its status is Proposed; owner approval is pending. ADR-0009 is reserved for the scalping layer.

| [ADR-0009](0009-autonomous-scalping-layer.md) | Autonomous Multi-Agent Scalping Decision Layer | Accepted (Observation Default) | 2026-12-31 |
| [ADR-0010](0010-capital-aware-sizing-and-equity-tiers.md) | Capital-Aware Position Sizing and Equity-Tier Horizon Policy | Accepted | 2026-12-31 |
| [ADR-0011](0011-public-economic-calendar.md) | Public economic calendar as the default entry gate | Accepted | 2026-12-31 |
| [ADR-0012](0012-minimum-lot-risk-exception.md) | Minimum-Lot Risk Exception (Hard 3.5% Cap, Max 1 Concurrent) | Accepted (Owner Ruling) | 2026-12-31 |
