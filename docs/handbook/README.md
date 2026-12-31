# Project APEX Operational Handbook

This handbook is the **single authoritative description** of how to install, configure, connect, operate, monitor, stop and recover Project APEX. The [README](../../README.md) is the entry point and links here. Other documents link to these pages instead of repeating procedures.

Documentation follows the [documentation protocol](../governance/documentation-protocol.md): every statement describes what the code does today. Each capability carries one of these labels:

| Label | Meaning |
| --- | --- |
| **Implemented** | The code exists in `src/apex` or `research/` on `develop`. |
| **Tested** | Implemented and covered by automated tests in CI. |
| **Shadow-only** | Runs on live or historical market data but records paper decisions only. It cannot send broker orders. |
| **Not started** / **Not supported** | No code exists, or the code deliberately refuses the operation. |

## Contents

| Page | Covers |
| --- | --- |
| [01 Installation and environment setup](01-installation.md) | Operating system, Python, uv, dependencies, checks, environment variables |
| [02 MT5, Wine and the read-only bridge](02-mt5-wine-bridge.md) | Terminal and bridge layout, start/stop, health probe, the Dec 30 login-loss incident |
| [03 Connecting an account securely](03-account-connection.md) | Demo vs live, read-only monitoring, environment secrets, account verification |
| [04 Broker profiles](04-broker-profiles.md) | Exness Standard, Standard Cent and Pro profiles |
| [05 Operating modes](05-operating-modes.md) | Research/backtest, shadow/paper, observation, demo orders (disabled), live (not supported) |
| [06 Start, stop and kill switch](06-start-stop-kill-switch.md) | Starting and stopping services, kill switches, suspensions, restart behaviour |
| [07 Monitoring, logs and reports](07-monitoring-logs-reports.md) | Status, heartbeat, ledgers, reports, scalping audit records |
| [08 Risk controls and charter limits](08-risk-controls.md) | Owner limits, drawdown halts, what prevents unapproved orders |
| [09 Multi-agent scalping approval flow](09-multi-agent-scalping-approval-flow.md) | Scanner, cost check, seven agents, strategy kill switch, circuit breakers |
| [10 Horizons and capital tiers](10-horizons-and-capital-tiers.md) | Swing, intraday and scalping horizons; capital-aware sizing and equity tiers |
| [11 Configuration reference](11-configuration-reference.md) | Settings and runtime configuration keys, defaults and limits |
| [12 Troubleshooting and recovery](12-troubleshooting-recovery.md) | Symptoms, causes, diagnostics and recovery; links to runbooks |
| [13 Security](13-security.md) | Secrets, bridge isolation, execution interlock, audit trail |
| [14 Testing and validation](14-testing-validation.md) | Local checks, CI jobs, research validation status |
| [15 Architecture and strategies](15-architecture-and-strategies.md) | Components, data flow, strategy catalogue and lifecycle status |

Example configuration files live in [examples/](examples/). CI loads them through `apex.config` and `apex.runtime.config`.

## Related documents

- [Handover](../../HANDOVER.md): repository topology, component status and open blockers (dated; check its verification section).
- [Runbooks](../runbooks/README.md): daily operations, incident response, restart and boot recovery, backup and restore, release procedure, paper-trading enablement checklist.
- [Live shadow runbook](../../research/live/README.md): Engine 02 (`apexlive`) operations.
- [Capability matrix](../status/CAPABILITIES.md): what is implemented, tested, shadow-only or not started.
- [Decision records](../decisions/README.md), including [ADR-0006](../decisions/0006-runtime-cutover-plan.md): proposed cut-over from `apexlive` to the `src/apex` runtime, gated on dual-run parity.
- [Project charter](../project-charter.md): objective, scope and owner risk limits.
- [Security policy](../../SECURITY.md).

## Safety summary

- APEX sends **no broker orders**. `apex.execution.ExecutionInterlock` keeps the live adapter disabled, `ApexPipeline` refuses `LIVE_BROKER` mode, and the MT5 bridge rejects every order function.
- The owner approved demo orders on the Exness MT5 demo account only after every scalping checkpoint passes. That approval does not change the code: demo order routing is still disabled, and real-money trading is not supported.
- Nothing in this repository is financial advice.
