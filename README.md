# Project APEX

Project APEX is a research-grade platform for **evidence-driven, adaptive, multi-asset systematic quantitative trading research**, with a separately governed execution layer planned for MetaTrader 5 (MT5).

The project is built in stages. Research comes before design, design comes before implementation, and implementation comes before any trading. Every stage ends in a review gate that the repository owner has to approve explicitly.

- **Repository:** https://github.com/manuelhorvey/Project-APEX
- **Owner:** manuelhorvey
- **License:** MIT (see [LICENSE](LICENSE))

## Current status

| Item | Status |
| --- | --- |
| Repository initialization | Done locally. This is the baseline commit. |
| Gate 1: Global scouting and research catalogue | In progress |
| Gates 2–5 | Not started |
| Trading code (data, regimes, strategies, risk, execution) | None. Not authorized yet. |
| Backtests or experiments | None run. The repository contains no results. |
| Live or demo trading | Not authorized |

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

## Intended architecture (proposal, not implemented)

This is the proposed target architecture. None of it exists in code yet, and each part needs its own approval before it is built.

1. Market data and macroeconomic inputs
2. Market regime detection (trend, range, volatility, momentum)
3. Strategy engines: trend and momentum/breakout, statistical mean reversion, volatility expansion/contraction, and other validated models
4. Signal selection and portfolio construction
5. Independent risk management engine
6. MT5 execution and order management
7. Monitoring, attribution and continuous validation

## Repository layout

```
Project-APEX/
├── README.md, LICENSE, CONTRIBUTING.md, SECURITY.md, CHANGELOG.md, CODE_OF_CONDUCT.md
├── pyproject.toml, uv.lock
├── docs/
│   ├── project-charter.md
│   ├── governance/        research governance and Git workflow
│   └── decisions/         architecture decision records (ADRs)
├── src/apex/              Python package (version marker only at this stage)
├── tests/unit/            smoke test for the tooling baseline
└── .github/               CI workflow, pull request and issue templates
```

Directories for research outputs, strategy code, configs, notebooks and reports will be added only when a gate justifies them. Empty directories are deliberately avoided.

## Development setup

Requirements: [uv](https://docs.astral.sh/uv/) and Python 3.11 or newer (uv can install a suitable Python for you).

```bash
uv sync                 # create .venv and install the project with dev tools from uv.lock
uv run ruff check .     # lint
uv run ruff format --check .
uv run mypy             # static type checks
uv run pytest           # tests
```

## Governance

- [Project charter](docs/project-charter.md): objective, scope, deployment constraints and owner authority
- [Research governance](docs/governance/research-governance.md): traceability, evidence classification and gate rules
- [Git workflow](docs/governance/git-workflow.md): branches, commits and pull requests
- [Contributing](CONTRIBUTING.md) and [Security](SECURITY.md)
- [Decision records](docs/decisions/)

## Safety and disclaimer

Nothing in this repository is financial advice, an offer, or a recommendation to trade any instrument. Trading leveraged products such as forex, CFDs, commodities and cryptocurrencies carries a high risk of loss.

**No live trading, demo trading or order placement is authorized by this repository.** No broker connection, credentials or account access are included. Any future trading activity requires the owner's separate, explicit approval.
