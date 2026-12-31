# Architecture decision records

Project APEX records significant decisions as Architecture Decision Records (ADRs) in this directory. See [ADR-0001](0001-record-architecture-decisions.md).

| ADR | Title | Status |
| --- | --- | --- |
| [0001](0001-record-architecture-decisions.md) | Record architecture decisions | Accepted |
| [0002](0002-python-tooling.md) | Python tooling | Accepted |
| [0003](0003-broker-agnostic-broker-profiles.md) | Broker-agnostic broker profiles | Accepted |
| [0004](0004-live-shadow-architecture.md) | Engine 02 live shadow architecture | Accepted |
| [0005](0005-production-package-architecture.md) | Production package architecture (`src/apex`) | Accepted |
| 0006 | *(unassigned)* | Vacant slot. No decision recorded. |
| [0007](0007-trade-management.md) | Advanced trade management and capital protection | Accepted |
| [0008](0008-restore-hard-rolling-drawdown-halts.md) | Restore hard rolling drawdown halts and enforce charter risk ceilings | Accepted (2026-12-31) |

## Vacant slot 0006

ADRs `0001`–`0005` and `0007` are present. File `0006-*.md` is absent.

The only repository reference to ADR-0006 is the unchecked PR C item in [`docs/engineering/streams/integration.md`](../engineering/streams/integration.md): CI research/live drift-parity job, capabilities matrix, CHANGELOG, README, runbook, and ADR-0006. No title, context, decision, or owner approval for slot 0006 was ever committed.

This index records the gap. It does not invent an architectural decision. A future ADR-0006 may be written only after the repository owner approves the decision it would document. Until then, [ADR-0005](0005-production-package-architecture.md) and [ADR-0007](0007-trade-management.md) remain the production-architecture records, including the hard-locked live execution interlock.
| [ADR-0009](0009-autonomous-scalping-layer.md) | Autonomous Multi-Agent Scalping Decision Layer | Accepted (Observation Default) | 2026-12-31 |
| [ADR-0010](0010-capital-aware-sizing-and-equity-tiers.md) | Capital-Aware Position Sizing and Equity-Tier Horizon Policy | Accepted | 2026-12-31 |
| [ADR-0011](0011-public-economic-calendar.md) | Public economic calendar as the default entry gate | Accepted | 2026-12-31 |
