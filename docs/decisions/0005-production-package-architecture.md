# ADR 0005: Production Package Architecture (`src/apex`)

| Field | Value |
| --- | --- |
| Status | Accepted (by owner instruction, 2026-12-25) |
| Date | 2026-12-25 |
| Deciders | manuelhorvey |
| Supersedes / Extends | Extends ADR-0002 (Python tooling), ADR-0003 (broker-agnostic profiles), ADR-0004 (live shadow architecture) |

## Context

Following the independent system audit of 2026-12-25 and completion of Wave 1 audit fixes (PRs #10–#12), Project APEX has a verified research backtest harness (`research/gate3/harness/src/apexbt`) and a running paper shadow engine (`research/live/src/apexlive`), while the production package `src/apex` is still a 6-line version marker.

The audit rated 13 of 18 target capabilities as *partially complete* or *not implemented* and recommended consolidating production-grade functionality into `src/apex` with strict architectural boundaries, independent risk authority, typed contracts, comprehensive tests, and enterprise engineering standards.

The owner instructed on 2026-12-25 to complete all partially implemented modules and build APEX to an **enterprise-grade** standard, including an execution and reconciliation architecture tested against a simulated broker and **hard-disabled** for real broker orders until explicit owner authorization is granted for demo paper trading.

## Decision

We establish `src/apex` as the single, modular, strictly typed production package for Project APEX. All 18 target capabilities map to explicit subpackages with typed public interfaces (`Protocol`, `dataclass`, Pydantic schemas), enforced dependency directions, and clear ownership for parallel implementation streams.

### 1. Component-to-Subpackage Mapping

| # | Target Capability (Audit Matrix) | Subpackage | Primary Responsibility |
| --- | --- | --- | --- |
| 1 | Production package & core types | `apex.domain` | Immutable core domain models (`Instrument`, `Bar`, `Signal`, `OrderIntent`, `RiskDecision`, `Order`, `Fill`, `Position`, `LedgerEvent`) and typed exception hierarchy. |
| 2 | Configuration & secrets hygiene | `apex.config` | Pydantic v2 settings, versioned YAML/JSON config schemas, strict env/vault-only secret loading. |
| 3 | Observability, logging & alerting | `apex.observability` | Structured JSON logging with secret redaction, correlation IDs, in-process metrics registry, alert dispatch hooks. |
| 4 | Market data engine | `apex.data` | Feed adapters (Binance, MT5 read-only, historical), bar store, fail-closed data-quality gate. |
| 5 | Broker profiles & symbol mapping | `apex.brokers` | Versioned broker profiles, canonical symbol mapping, runtime spec validation, MT5 read-only client and Wine-side bridge server code (moved into repo). |
| 6 | Strategy & signal engine | `apex.strategies` | Strategy `Protocol`, lifecycle-tracked registry (`exploratory`, `shadow`, `paper`, `retired`), pinned code-hash verification. |
| 7 | Regime engine | `apex.regimes` | Causal market-regime classification (`RegimeClassifier`, `RegimeState`) shared by research and live paths. |
| 8 | Strategy selection engine | `apex.selection` | Equal-weight baseline allocator plus zero-authority challenger loggers (Bayesian, bandit, etc.). |
| 9 | Portfolio construction | `apex.portfolio` | Multi-strategy slot allocation, risk-budget distribution, target position sizing. |
| 10 | Independent risk engine | `apex.risk` | **Independent risk authority** with veto power over every `OrderIntent`; enforces owner limits (1% per trade, 2% aggregate, 2.5% daily DD, 4% 5-day DD, 6% 20-day DD, 1:2.5 min R:R), correlation/exposure/margin caps, global kill switch, and persistent risk state. |
| 11 | Execution & OMS | `apex.execution` | Order Management System converting risk-approved intents into broker orders. Defaults to simulated broker; real broker adapter is **hard-disabled** behind `ExecutionInterlock` requiring explicit owner enablement and non-read-only credentials (never enabled in Wave 2). |
| 12 | Reconciliation | `apex.reconciliation` | Compares local OMS/position state against broker-reported positions, orders, and balances; emits severity-rated discrepancies and triggers risk halt on critical mismatch. |
| 13 | Monitoring, ledger & supervision | `apex.monitoring` | Hash-chained tamper-evident decision ledger, forecast-band drift monitoring, health checks, process supervision. |
| 14 | Model governance | `apex.governance` | Pre-registered model/strategy registry, owner approval records, code-hash pinning, immutable audit trail. |
| 15 | Execution simulation (WP-10) | `apex.simulation` | Realistic execution simulator (spread, slippage, latency, partial fills, rejections, margin) for pre-demo validation. |
| 16 | Operational CLI | `apex.cli` | Typed command-line entrypoints for config validation, health checks, shadow/sim runs, and kill-switch operations. |
| 17 | Backtest & validation harness | `research/gate3/harness` (`apexbt`) | Retained as reproducible research backbone; parity-tested against `src/apex` production ports. |
| 18 | CI, security & engineering standards | `.github/workflows/ci.yml`, `docs/engineering/standards.md` | Strict `mypy`, `ruff`, `pytest` markers, >=85% coverage gate for `src/apex`, import-boundary tests, `pip-audit` dependency scanning, `CODEOWNERS`, `pre-commit`. |

### 2. Dependency Direction Rules (Enforced by Automated Tests)

`src/apex` follows a strict directed acyclic graph (DAG). Any violation fails CI via `tests/unit/test_architecture_boundaries.py`.

| Layer | Subpackages | Allowed `apex.*` Imports | Explicitly Forbidden |
| --- | --- | --- | --- |
| L0 | `apex.domain` | *(none — stdlib only)* | All other `apex.*` subpackages |
| L1 | `apex.config`, `apex.observability` | `apex.domain` | L2–L8 |
| L2 | `apex.data`, `apex.brokers`, `apex.governance` | L0–L1 | L3–L8 |
| L3 | `apex.strategies`, `apex.regimes` | L0–L2 (`apex.data`, `apex.governance`) | `apex.execution`, `apex.reconciliation`, `apex.risk`, `apex.brokers`, `apex.cli` |
| L4 | `apex.selection`, `apex.portfolio` | L0–L3 | `apex.execution`, `apex.reconciliation`, `apex.cli` |
| L5 | `apex.risk` | L0–L2, `apex.portfolio` | `apex.strategies`, `apex.execution`, `apex.reconciliation`, `apex.cli` |
| L6 | `apex.simulation`, `apex.execution`, `apex.reconciliation` | L0–L2, `apex.risk` (plus `apex.simulation` -> `apex.execution`) | `apex.strategies`, `apex.selection`, `apex.cli` |
| L7 | `apex.monitoring` | L0–L6 (read-only interfaces) | `apex.cli` |
| L8 | `apex.cli` | Any `apex.*` (composition root) | — |

Key architectural invariants:
1. **Strategies never touch execution:** `apex.strategies` emits pure `Signal` objects and cannot import `apex.execution`, `apex.brokers`, or `apex.risk`.
2. **Risk is an independent authority:** `apex.risk` is decoupled from strategy logic and execution adapters. Only `RiskAuthority.evaluate(intent)` may produce an approved `RiskDecision`. `apex.execution` must reject any `OrderIntent` lacking a valid, unexpired, approved `RiskDecision`.
3. **Hard-disabled live execution interlock:** `apex.execution.ExecutionInterlock` defaults to `ExecutionMode.SIMULATED`. Attempting to instantiate or route to a live broker adapter raises `ExecutionInterlockError` unless explicit owner authorization flags, non-read-only credentials, and environment guards are all satisfied. Wave 2 never enables real broker execution.

### 3. Migration Plan from `research/`

- `research/gate3/harness` (`apexbt`), `research/live` (`apexlive`), and `research/brokers` remain in place as **immutable, reproducible historical artifacts** supporting Gates 1–3C and the active shadow logs.
- Production modules in `src/apex` will port or wrap verified research logic cleanly with **numerical parity tests** ensuring identical signals, sizing, cost accounting, and risk decisions on shared fixtures before any live cutover.
- The untracked Wine-side MT5 read-only bridge server (`/workspace/mt5/bridge/`) will be brought into `src/apex/brokers/mt5_bridge/` under version control and CI testing (Stream 1).

### 4. Parallel Wave 2 Stream Ownership

To allow parallel implementation without merge conflicts, Wave 2 module work is partitioned into 5 non-overlapping streams:

| Stream | Owned Paths | Scope |
| --- | --- | --- |
| **Stream 1: Data & Brokers** | `src/apex/data/**`, `src/apex/brokers/**`, `tests/**/test_data*.py`, `tests/**/test_brokers*.py` | Market data feeds, bar store, fail-closed data-quality gate, broker profiles, symbol mapper, MT5 read-only client + bridge server code brought into repo. |
| **Stream 2: Research-to-Prod Alpha** | `src/apex/strategies/**`, `src/apex/regimes/**`, `src/apex/selection/**`, `src/apex/portfolio/**`, `tests/**/test_strategies*.py`, `tests/**/test_regimes*.py`, `tests/**/test_selection*.py`, `tests/**/test_portfolio*.py` | Strategy registry & ported shadow strategies with parity tests, causal regime engine, equal-weight + challenger selection, portfolio constructor. |
| **Stream 3: Independent Risk Authority** | `src/apex/risk/**`, `tests/**/test_risk*.py` | Standalone risk engine with veto power, all owner limits (1%/2%/2.5%/4%/6%/1:2.5), correlation/currency/margin caps, kill switch, persistent risk state store. |
| **Stream 4: Execution, Sim & Reconciliation** | `src/apex/execution/**`, `src/apex/simulation/**`, `src/apex/reconciliation/**`, `tests/**/test_execution*.py`, `tests/**/test_simulation*.py`, `tests/**/test_reconciliation*.py` | Execution simulator (WP-10), OMS, simulated broker adapter, hard-disabled live adapter interlock, broker/local state reconciler. |
| **Stream 5: Monitoring, Governance & CLI** | `src/apex/monitoring/**`, `src/apex/governance/**`, `src/apex/cli/**`, `tests/**/test_monitoring*.py`, `tests/**/test_governance*.py`, `tests/**/test_cli*.py` | Hash-chained ledger with off-box anchoring, forecast-band drift monitor, health/supervisor, model registry & code-hash verifier, operational CLI. |

Shared foundation files (`src/apex/domain/`, `src/apex/config/`, `src/apex/observability/`, `pyproject.toml`) are frozen during parallel stream work; any contract change goes through a small prerequisite PR into `develop`.

## Consequences

- **Positive:** Clean separation of concerns; automated enforcement of risk and execution boundaries; parallel development without merge conflicts; enterprise-grade typing, testing, and security gates in CI.
- **Trade-off:** Initial foundation adds interface boilerplate before full implementations land, and streams must respect the shared domain contracts.

## Update 2026-12-31: trade-management contract types in the domain layer

The shared trade-management contract types listed in
`docs/engineering/trade-management.md` now live in
`apex.domain.trade_management` (stdlib plus `apex.domain.types` only).
`apex.trade_management.types` re-exports them. `ManagementContext` remains in
`apex.trade_management` because it references `apex.regimes.RegimeState`.
