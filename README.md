# Project APEX

Project APEX is a research-grade platform for **evidence-driven, adaptive, multi-asset systematic quantitative trading research**, with a separately governed execution layer for MetaTrader 5 (MT5). Live and demo broker orders remain hard-locked.

The project is built in stages. Research comes before design, design comes before implementation, and implementation comes before any trading. Every stage ends in a review gate that the repository owner has to approve explicitly.

- **Repository:** https://github.com/manuelhorvey/Project-APEX
- **Owner:** manuelhorvey
- **License:** MIT (see [LICENSE](LICENSE))
- **Resume here:** [HANDOVER.md](HANDOVER.md) and [docs/governance/task-registry.json](docs/governance/task-registry.json)

## Current status

Verified on `develop` at `8d302b2` (PR #24 merge, 2026-12-25). Wave 2 closed at `57c758f` (PR #20). GitHub's default branch `main` is still the foundation commit `375f662`. See [HANDOVER.md](HANDOVER.md) for SHAs, blockers, and verification commands.

| Item | Status |
| --- | --- |
| Gate 1: Global scouting and research catalogue | Done (77 candidates) |
| Gate 2: Evidence and elimination | Done, with an independent audit |
| Gate 3 / 3B: Quantitative benchmarking and instrument discovery | Done, with independent audits. About 42,000 configurations logged across Gates 3, 3B and 3C. |
| Gate 3C: Strategy selection and allocation comparison | Done. Equal weight across surviving strategies matched or beat the adaptive methods tested. |
| Gates 4–5: System synthesis and final ratification | Not started |
| Independent system audit | Done 2026-12-25. See [docs/status/AUDIT-2026-12-25.md](docs/status/AUDIT-2026-12-25.md). |
| Research code | Backtest harness `apexbt` (`research/gate3/harness/`), broker profiles (`research/brokers/`), live shadow engine `apexlive` (`research/live/`). |
| Production package | `src/apex` on `develop` (Wave 2 PRs #13–#20 plus Wave 1 PRs #21–#24): domain, config, data, brokers, strategies, regimes, selection, portfolio, risk, execution, simulation, reconciliation, monitoring, governance, CLI, trade management, runtime, economic calendar adapter. |
| Validated strategies | **None.** No strategy passes the cumulative multiple-testing bar (deflated Sharpe ratio >= 0.95). |
| Live shadow (paper only) | Engine 02 (`apexlive`) remains the running paper shadow. Lifecycle label: **SHADOW MODE — exploratory (unvalidated; stages 5–6 not passed)**. See [research/registry/strategy_registry.md](research/registry/strategy_registry.md). |
| `apex.runtime` pipeline | On `develop` (PR #21): `apex run-shadow` / `apex replay`, XAUUSD session fix. Trade management is wired default OFF (PR #24). Dual-run artefacts for 2025-to-present are still missing. |
| Market data connections | Binance public BTCUSDT klines, and a **read-only** MT5 market-data connection. The bridge whitelist refuses every order function. Historical parquet datasets are gitignored and local-only. |
| Order execution and reconciliation | OMS, WP-10 simulator, and reconciler exist and run against simulated brokers. `Mt5LiveBrokerAdapter` is hard-locked by `ExecutionInterlock`. `DefaultReconciler` flags missing or non-positive stops as `UNPROTECTED_POSITION`. |
| Trade management | `apex.trade_management` is on `develop` (ADR-0007). Runtime wiring defaults OFF. The `apexbt` hook defaults OFF. Empirical 162-run evaluation is not in Git (`0/162`). Calendar adapter landed in PR #23 and is not yet wired into runtime. |
| Demo or live trading | Not authorized. Live execution remains hard-locked. |

## Research programme

The research runs through five gates. Each gate produces a written, source-linked deliverable, and the next gate starts only after the owner approves it.

| Gate | Name | Purpose | Deliverable |
| --- | --- | --- | --- |
| 1 | Global scouting | Survey documented systematic strategies and research methods across academic, institutional and practitioner sources. | Research catalogue and source catalogue (target: 50–100 candidates) |
| 2 | Evidence and elimination | Critically evaluate candidates and remove weak, overfitted, poorly documented or unrealistic ones. | Shortlist of about 10–15 serious candidates, with reasons for each exclusion |
| 3 | Quantitative benchmarking | Test the strongest candidates independently on consistent data, costs, validation windows and benchmarks. | Benchmark report narrowing the field to about 3–5 candidates |
| 4 | System synthesis | Combine complementary strategies into one regime-aware, multi-strategy architecture and compare it with its components. | Proposed system design and comparison results |
| 5 | Final ratification | Produce the definitive specification, validation report, risk rules and implementation blueprint. | Ratified system specification, approved by the owner |

Guiding principles:

- **No strategy loyalty.** A famous strategy that fails testing is discarded.
- **No unnecessary complexity.** If a simple model performs as well as a complex or machine-learning model, the simple model is preferred.
- **Portfolio-level thinking.** Strategies are judged on how they work together, not only on their standalone results.
- **Separation of concerns.** Research, risk management and execution stay architecturally separate.

## Architecture

The target architecture, and where each part stands on `develop`:

1. Market data and macroeconomic inputs: `apex.data` feeds, bar store, fail-closed quality gate, and Exness metals session schedule. `apex.trade_management.calendar` can load caller-supplied snapshots; runtime wiring and an authorized live source remain open.
2. Market regime detection: `apex.regimes.CausalTrendVolRegimeClassifier`.
3. Strategy engines: `apex.strategies` ports of the shadow registry, with research copies retained under `research/`.
4. Signal selection and portfolio construction: equal-weight selector and portfolio constructor; Bayesian and bandit challengers have zero authority.
5. Independent risk management engine: `apex.risk.IndependentRiskAuthority` with owner limits, rolling breakers, durable state, and kill switch.
6. MT5 execution and order management: OMS and simulator are implemented. Live/demo routing stays hard-locked.
7. Monitoring, attribution and continuous validation: hash-chained ledger, drift monitor, supervisor, and operational CLI.
8. Trade management: `apex.trade_management` proposes modifications only; broker snapshot confirmation is required before local state advances.

Layering rules are recorded in [ADR-0005](docs/decisions/0005-production-package-architecture.md) and [ADR-0007](docs/decisions/0007-trade-management.md). ADR slot `0006` is vacant; see [docs/decisions/README.md](docs/decisions/README.md).

## Repository layout

```
Project-APEX/
├── README.md, HANDOVER.md, LICENSE, CONTRIBUTING.md, SECURITY.md, CHANGELOG.md, CODE_OF_CONDUCT.md
├── pyproject.toml, uv.lock
├── docs/
│   ├── project-charter.md
│   ├── governance/        research governance, Git workflow, task registry
│   ├── decisions/         architecture decision records (ADRs)
│   ├── engineering/       standards, stream notes, trade-management reference
│   ├── runbooks/          paper-only operations
│   └── status/            audit and status summaries
├── src/apex/              production package (Wave 2, on develop)
├── tests/                 unit, integration, and failure-mode tests for src/apex
├── research/
│   ├── strategy-catalogue/  Gate 1 catalogue
│   ├── reports/             Gate 2 reports and synthesis
│   ├── brokers/             broker profiles, feasibility, MT5 read-only export scripts
│   ├── gate3/               Gate 3 data pipeline, apexbt harness, specialist reports
│   ├── gate3b/              Gate 3B instrument discovery and audit
│   ├── gate3c/              Gate 3C selection study
│   ├── live/                Engine 02 live shadow (apexlive), forecasts, runbook
│   └── registry/            strategy lifecycle registry
└── .github/               CI workflow, pull request and issue templates
```

Market data (Parquet) is not stored in Git.

## Development setup

Requirements: [uv](https://docs.astral.sh/uv/) and Python 3.11 or newer (uv can install a suitable Python for you).

```bash
uv sync                 # create .venv and install the project with dev tools from uv.lock
uv run ruff check .     # lint
uv run ruff format --check .
uv run mypy             # static type checks
uv run pytest --cov=src/apex --cov-fail-under=85
```

CI-equivalent root pytest on current `develop` (`8d302b2`) is **324 passed, 2 skipped**, **90.17%** coverage, when `research/live/.venv` is absent. With that venv present: **325 passed, 1 skipped**, **90.43%**. The historical Wave 2 baseline at `57c758f` was **244 passed, 2 skipped**, **90.60%**. See [HANDOVER.md](HANDOVER.md).

### Quickstart: backtest harness (`apexbt`)

```bash
cd research/gate3/harness
uv sync --locked --extra dev --python 3.11
uv run --no-sync ruff check src/ tests/ scripts/
uv run --no-sync mypy src/ tests/ scripts/
uv run --no-sync pytest
```

The harness reads market data from `$APEX_DATA_ROOT` (default `<repo>/research/gate3/data`). See [research/gate3/harness/DESIGN.md](research/gate3/harness/DESIGN.md).

### Quickstart: live shadow engine (`apexlive`)

```bash
cd research/live
uv sync --locked --extra dev --python 3.11
uv run --no-sync ruff check src/ tests/ scripts/
uv run --no-sync mypy src/ tests/ scripts/
uv run --no-sync pytest
```

Operations (start, stop, monitor, MT5 supervisor) are described in the [live shadow runbook](research/live/README.md) and [docs/runbooks/](docs/runbooks/). The shadow engine is paper only and has no order path.

### Production CLI (`apex`)

```bash
uv run apex --help
uv run apex status --shadow-dir /path/to/shadow
```

On `develop` the CLI covers config checks, ledger verification, backup/anchor, kill switch, suspend/resume, registry, `run-shadow`, and `replay`.

## Governance

- [Handover](HANDOVER.md): verified topology, component status, blockers, next actions
- [Task registry](docs/governance/task-registry.json): Phase 1–9 workstreams
- [Project charter](docs/project-charter.md): objective, scope, deployment constraints and owner authority
- [Research governance](docs/governance/research-governance.md): traceability, evidence classification and gate rules
- [Git workflow](docs/governance/git-workflow.md): branches, commits and pull requests
- [Contributing](CONTRIBUTING.md) and [Security](SECURITY.md)
- [Decision records](docs/decisions/)

## Safety and disclaimer

Nothing in this repository is financial advice, an offer, or a recommendation to trade any instrument. Trading leveraged products such as forex, CFDs, commodities and cryptocurrencies carries a high risk of loss.

**No live trading, demo trading or order placement is authorized.** `apex.execution.ExecutionInterlock` keeps the live adapter hard-locked. The MT5 connection is read-only and refuses every trading function. Shadow mode records virtual paper decisions only. Any trading activity requires the owner's separate, explicit approval. See [docs/runbooks/paper-trading-enablement.md](docs/runbooks/paper-trading-enablement.md).
