# Project APEX

Project APEX is a research-grade platform for **evidence-driven, adaptive, multi-asset systematic quantitative trading research**, with a separately governed execution layer planned for MetaTrader 5 (MT5).

The project is built in stages. Research comes before design, design comes before implementation, and implementation comes before any trading. Every stage ends in a review gate that the repository owner has to approve explicitly.

- **Repository:** https://github.com/manuelhorvey/Project-APEX
- **Owner:** manuelhorvey
- **License:** MIT (see [LICENSE](LICENSE))

## Current status

As of 2026-12-25 (after the independent audit, see [docs/status/AUDIT-2026-12-25.md](docs/status/AUDIT-2026-12-25.md)):

| Item | Status |
| --- | --- |
| Gate 1: Global scouting and research catalogue | Done (77 candidates) |
| Gate 2: Evidence and elimination | Done, with an independent audit |
| Gate 3 / 3B: Quantitative benchmarking and instrument discovery | Done, with independent audits. About 42,000 configurations logged across Gates 3, 3B and 3C. |
| Gate 3C: Strategy selection and allocation comparison | Done. Equal weight across surviving strategies matched or beat the adaptive methods tested. |
| Gates 4–5: System synthesis and final ratification | Not started |
| Research code | Backtest and validation harness `apexbt` (`research/gate3/harness/`), broker profiles (`research/brokers/`), live shadow engine `apexlive` (`research/live/`). `src/apex/` is still a version marker. |
| Validated strategies | **None.** No strategy passes the cumulative multiple-testing bar (deflated Sharpe ratio >= 0.95). |
| Live shadow (paper only) | Running since 2026-12-25: BTC T09 Donchian (D1/H4/H1), NZDJPY H4 squeeze, XAUUSD H4 Donchian, BTC H4 momentum and volatility-expansion challengers, two USDJPY M15 breakouts, the equal-weight portfolio, and two zero-authority selection challengers. Lifecycle label: **SHADOW MODE — exploratory (unvalidated; stages 5–6 not passed)**. See [research/registry/strategy_registry.md](research/registry/strategy_registry.md). |
| Market data connections | Binance public BTCUSDT klines, and a **read-only** MT5 market-data connection to an Exness demo (bridge whitelist refuses every order function). |
| Order execution and reconciliation | **Not implemented.** No order code exists. |
| Demo or live trading | Not authorized. Nothing in this repository can place orders. |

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

The target architecture, and where each part stands today:

1. Market data and macroeconomic inputs: research pipeline and live adapters (Binance public, read-only MT5) exist; data-quality flags do not yet block decisions.
2. Market regime detection: research scripts only.
3. Strategy engines: research implementations under `research/`, loaded by the harness and the shadow engine.
4. Signal selection and portfolio construction: offline Gate 3C study; the live equal-weight book and zero-authority challengers are shadow only.
5. Independent risk management engine: owner limits and the approved rolling breakers are implemented in `apexbt.risk` and shared by backtests and shadow mode; it is a library call, not a separate authority.
6. MT5 execution and order management: **not implemented**.
7. Monitoring, attribution and continuous validation: hash-chained shadow ledger and forecast-band monitor exist.

## Repository layout

```
Project-APEX/
├── README.md, LICENSE, CONTRIBUTING.md, SECURITY.md, CHANGELOG.md, CODE_OF_CONDUCT.md
├── pyproject.toml, uv.lock
├── docs/
│   ├── project-charter.md
│   ├── governance/        research governance and Git workflow
│   ├── decisions/         architecture decision records (ADRs)
│   └── status/            audit and status summaries
├── research/
│   ├── strategy-catalogue/  Gate 1 catalogue
│   ├── reports/             Gate 2 reports and synthesis
│   ├── brokers/             broker profiles, feasibility, MT5 read-only export scripts
│   ├── gate3/               Gate 3 data pipeline, apexbt harness, specialist reports
│   ├── gate3b/              Gate 3B instrument discovery and audit
│   ├── gate3c/              Gate 3C selection study
│   ├── live/                Engine 02 live shadow (apexlive), forecasts, runbook
│   └── registry/            strategy lifecycle registry
├── src/apex/              Python package (version marker)
├── tests/unit/            smoke test for the tooling baseline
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
uv run pytest           # tests
```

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

Operations (start, stop, monitor, MT5 supervisor) are described in the [live shadow runbook](research/live/README.md). The shadow engine is paper only and has no order path.

## Governance

- [Project charter](docs/project-charter.md): objective, scope, deployment constraints and owner authority
- [Research governance](docs/governance/research-governance.md): traceability, evidence classification and gate rules
- [Git workflow](docs/governance/git-workflow.md): branches, commits and pull requests
- [Contributing](CONTRIBUTING.md) and [Security](SECURITY.md)
- [Decision records](docs/decisions/)

## Safety and disclaimer

Nothing in this repository is financial advice, an offer, or a recommendation to trade any instrument. Trading leveraged products such as forex, CFDs, commodities and cryptocurrencies carries a high risk of loss.

**No live trading, demo trading or order placement is authorized.** The repository contains no order-execution code. The only broker connection is a read-only MT5 market-data link to a demo account, whose bridge refuses every trading function. Shadow mode records virtual paper decisions only. Any trading activity requires the owner's separate, explicit approval.
