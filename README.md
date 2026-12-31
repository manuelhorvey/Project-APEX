# Project APEX

Project APEX is a systematic, multi-asset trading research and execution platform for MetaTrader 5 (MT5). It combines a research programme, a production Python package (`src/apex`), backtest and paper-shadow engines, and an independent risk authority. **APEX sends no broker orders today:** demo order routing is disabled and real-money trading is not supported.

- **Repository:** https://github.com/manuelhorvey/Project-APEX
- **Owner:** manuelhorvey
- **License:** MIT ([LICENSE](LICENSE))
- **Operational handbook:** [docs/handbook/](docs/handbook/README.md) (authoritative for installation, configuration, operation and recovery)
- **Handover:** [HANDOVER.md](HANDOVER.md)

## Quick Start

```bash
git clone https://github.com/manuelhorvey/Project-APEX.git
cd Project-APEX
git checkout develop                                   # production work lives on develop
uv sync --locked --python 3.11                         # install locked dependencies
uv run --no-sync pytest                                # run the test suite
uv run --no-sync apex check-config docs/handbook/examples/settings-shadow.yaml
uv run --no-sync apex status --shadow-dir /workspace/apex-shadow --json   # paper shadow health
```

This installs and checks the software. It does not connect to a broker or place orders. Next steps, including MT5 setup, are in the [handbook](docs/handbook/README.md).

## 1. What Project APEX is

A research-grade platform for evidence-driven systematic trading across forex, metals, commodities, indices and crypto, with a separately governed MT5 execution layer. Research comes before design, design before implementation, and implementation before any trading. Each stage ends in a review gate that the owner approves explicitly.

## 2. Mission and objectives

Find the best strategy per instrument and grow capital within fixed, owner-ratified risk limits. Selection must be validated walk-forward, every trial counted, and a strategy that fails testing is discarded. The long-term target is a regime-aware, multi-strategy system operating across swing, intraday and scalping horizons. No real-money accounts are used for now; the goal is proof on real-time, changing market data.

## 3. Core capabilities

| Capability | Status |
| --- | --- |
| Backtesting harness `apexbt` | Implemented, tested |
| Live paper shadow engine `apexlive` (Engine 02) | Implemented, tested, shadow-only |
| Production runtime `apex.runtime` (`apex run-shadow`, `apex replay`) with historical, Binance and read-only MT5 feeds | Implemented, tested, shadow-only |
| Independent risk authority with charter ceilings | Implemented, tested |
| OMS, execution simulator, reconciler | Implemented, tested against simulated brokers |
| Trade management | Implemented, tested, default off |
| Multi-agent scalping decision layer | Implemented, tested, observation mode by default, no CLI |
| Capital-aware sizing and equity tiers | Implemented, tested, library only |
| Economic calendar adapters and runtime calendar status | Implemented, tested |
| Demo broker orders | Disabled |
| Live (real-money) trading | Not supported |

Details and evidence: [handbook 15](docs/handbook/15-architecture-and-strategies.md).

## 4. Supported asset classes and instruments

The research universe covers FX majors and crosses, metals (XAUUSD, XAGUSD), energy (WTI, Brent, natural gas) and BTCUSD. The scalping scanner's default universe has 41 symbols, adding ETHUSD and the indices US30, US500, USTEC, DE30, UK100 and JP225. Availability depends on the broker; see [handbook 04](docs/handbook/04-broker-profiles.md) and [handbook 09](docs/handbook/09-multi-agent-scalping-approval-flow.md).

## 5. Supported trading strategies

Donchian trend ensembles, volatility squeeze breakout, rate-of-change trend, volatility expansion and session opening-range breakouts run in the paper shadow. Five scalping detectors are implemented for observation. **No strategy is validated**: none passes the multiple-testing bar, and the shadow set is labelled exploratory. Catalogue: [handbook 15](docs/handbook/15-architecture-and-strategies.md#strategy-catalogue).

## 6. Multi-agent architecture

The scalping layer uses seven agent roles: six independent assessors (Market Intelligence, Strategy Specialist, Quantitative Validation, Execution Intelligence, Risk Authority, Adversarial Reviewer) and a Final Approval Coordinator. Any mandatory veto blocks the trade regardless of confidence. See [handbook 09](docs/handbook/09-multi-agent-scalping-approval-flow.md).

## 7. Risk management philosophy

An independent risk authority signs every approved decision, and the OMS verifies that signature. Owner limits are hard ceilings: 1% risk per trade, 2% aggregate open risk, 4 concurrent positions, minimum 1:2.5 reward-to-risk, 2.5% daily drawdown halt, and hard rolling halts at 5-day 4% and 20-day 6%. See [handbook 08](docs/handbook/08-risk-controls.md).

## 8. Execution architecture

Order intents flow through selection, portfolio construction and the risk authority to the OMS, which routes only to the simulated broker. `ExecutionInterlock` keeps the live adapter disabled, `ApexPipeline` refuses live-broker mode, and the MT5 bridge rejects order functions. See [handbook 05](docs/handbook/05-operating-modes.md).

## 9. Supported brokers and MT5 integration

Broker-specific details live in broker profiles: Exness Standard, Exness Standard Cent and Exness Pro, plus an IC Markets reference profile. MT5 runs under Wine and is reached through a read-only RPyC bridge on `127.0.0.1:18812`. See [handbook 02](docs/handbook/02-mt5-wine-bridge.md) and [handbook 04](docs/handbook/04-broker-profiles.md).

## 10. System requirements

Linux, [uv](https://docs.astral.sh/uv/), Python 3.11 or newer, Git. MT5 market data additionally needs Wine 11, Xvfb and Windows Python. See [handbook 01](docs/handbook/01-installation.md).

## 11. Technology stack

Python, pydantic and pydantic-settings, PyYAML, uv, Ruff, mypy, pytest, RPyC, MetaTrader 5 under Wine, GitHub Actions.

## 12. Project architecture and directory structure

```
Project-APEX/
├── README.md, HANDOVER.md, CONTRIBUTING.md, SECURITY.md, CHANGELOG.md, LICENSE, .env.example
├── pyproject.toml, uv.lock
├── docs/
│   ├── handbook/          operational handbook (authoritative procedures)
│   ├── project-charter.md
│   ├── governance/        research governance, Git workflow, documentation protocol, task registry
│   ├── decisions/         architecture decision records (ADRs)
│   ├── engineering/       standards, stream notes, trade management, calendar, dual-run harness
│   ├── runbooks/          paper-only operations and recovery
│   ├── audits/, research/, status/
├── scripts/               documentation synchronization gate
├── src/apex/              production package
├── tests/                 unit, integration and failure-mode tests
├── research/              catalogues, reports, broker profiles, apexbt harness, apexlive shadow, registries, studies
└── .github/               CI workflow, pull request and issue templates
```

Market data (Parquet) is not stored in Git.

## 13. Installation

See [handbook 01](docs/handbook/01-installation.md).

## 14. Configuration

Settings and runtime configuration schemas, defaults and limits: [handbook 11](docs/handbook/11-configuration-reference.md). Environment variables: [handbook 01](docs/handbook/01-installation.md#environment-variables) and [.env.example](.env.example).

## 15. Account connection

Read-only connection to the Exness MT5 demo, with secrets supplied only through environment variables: [handbook 03](docs/handbook/03-account-connection.md).

## 16. Starting the system

See [handbook 06](docs/handbook/06-start-stop-kill-switch.md#start-the-paper-shadow-stack).

## 17. Stopping the system safely

See [handbook 06](docs/handbook/06-start-stop-kill-switch.md#stop-safely).

## 18. Monitoring live operations

See [handbook 07](docs/handbook/07-monitoring-logs-reports.md) and [daily operations](docs/runbooks/daily-operations.md).

## 19. Interpreting logs and reports

See [handbook 07](docs/handbook/07-monitoring-logs-reports.md#logs).

## 20. Testing and validation

See [handbook 14](docs/handbook/14-testing-validation.md).

## 21. Troubleshooting

See [handbook 12](docs/handbook/12-troubleshooting-recovery.md).

## 22. Security

See [handbook 13](docs/handbook/13-security.md) and [SECURITY.md](SECURITY.md).

## 23. Detailed documentation

- [Operational handbook](docs/handbook/README.md)
- [Handover](HANDOVER.md)
- [Project charter](docs/project-charter.md)
- [Documentation protocol](docs/governance/documentation-protocol.md)
- [Research governance](docs/governance/research-governance.md) and [Git workflow](docs/governance/git-workflow.md)
- [Decision records](docs/decisions/README.md)
- [Runbooks](docs/runbooks/README.md)
- [Live shadow runbook](research/live/README.md)
- [Strategy registry](research/registry/strategy_registry.md)
- [Contributing](CONTRIBUTING.md)

## Governance

Work happens on topic branches and merges into `develop` through pull requests with passing CI. `main` is promoted only with owner approval. Documentation is part of every change; see [CONTRIBUTING.md](CONTRIBUTING.md#documentation-is-part-of-every-change).

## Safety and disclaimer

Nothing in this repository is financial advice. Trading leveraged products carries a high risk of loss. APEX places no broker orders: the execution interlock, the unimplemented live adapter and the read-only MT5 bridge prevent it. Any demo order activity requires every checkpoint to pass and the owner's explicit approval.
