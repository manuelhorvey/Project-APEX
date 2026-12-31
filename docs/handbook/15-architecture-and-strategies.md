# 15 Architecture and Strategies

Architecture decisions: [ADR-0005](../decisions/0005-production-package-architecture.md) (production package), [ADR-0004](../decisions/0004-live-shadow-architecture.md) (live shadow), [ADR-0007](../decisions/0007-trade-management.md) (trade management). Stream notes: [`docs/engineering/streams/`](../engineering/streams/).

## Components

| Package | Responsibility | Status |
| --- | --- | --- |
| `apex.domain` | Shared types and exceptions | Implemented, tested |
| `apex.config` | Settings schema and secret-safe loader | Implemented, tested |
| `apex.data` | Binance public feed, MT5 read-only feed, historical loader, bar store, quality gate, sessions | Implemented, tested |
| `apex.brokers` | Broker profiles, sizing, symbol mapping, read-only MT5 bridge | Implemented, tested |
| `apex.strategies` | Ports of the shadow registry strategies | Implemented, tested |
| `apex.regimes` | Causal trend/volatility regime classifier | Implemented, tested |
| `apex.selection` | Equal-weight selector; Bayesian and bandit challengers with zero authority | Implemented, tested |
| `apex.portfolio` | Equal-weight portfolio constructor emitting order intents | Implemented, tested |
| `apex.risk` | Independent risk authority, sizing, drawdown, exposure, kill switch, durable state, IPC | Implemented, tested |
| `apex.execution` | OMS, decision verification, interlock, hard-disabled live adapter | Implemented, tested; broker routing disabled |
| `apex.simulation` | WP-10 execution simulator and simulated broker | Implemented, tested |
| `apex.reconciliation` | Local vs broker state reconciliation, unprotected-position detection | Implemented, tested |
| `apex.trade_management` | Rules, state machine, protection verifier, emergency controller, calendar adapter | Implemented, tested; runtime wiring default off |
| `apex.runtime` | `ApexPipeline`, runtime config, feeds, calendar gate, hygiene, shadow profiles | Implemented, tested, shadow-only |
| `apex.scalping` | Scanner, costs, seven agents, strategy kill switch, circuit breakers, horizons, capital-aware sizing | Implemented, tested; observation by default; no CLI |
| `apex.monitoring`, `apex.observability` | Ledgers, anchors, drift monitor, supervisor, controls, logging, metrics | Implemented, tested |
| `apex.governance` | Model registry and audit | Implemented, tested |
| `apex.cli` | `apex` command | Implemented, tested |
| `research/gate3/harness` (`apexbt`) | Backtest harness | Implemented, tested |
| `research/live` (`apexlive`) | Engine 02 live paper shadow | Implemented, tested, shadow-only |

## Runtime data flow

```mermaid
flowchart LR
  D[Data feeds<br/>historical / Binance / MT5 read-only] --> Q[Quality gate]
  Q --> S[Strategies + regime]
  S --> SEL[Selection]
  SEL --> P[Portfolio constructor]
  P --> R[Independent risk authority]
  R -->|signed decision| O[OMS]
  O --> SIM[Simulated broker]
  SIM --> REC[Reconciler]
  REC --> L[Hash-chained ledger + monitoring]
```

## Strategy catalogue

Full research catalogue and lifecycle: [strategy registry](../../research/registry/strategy_registry.md), [Gate 1 catalogue](../../research/strategy-catalogue/gate1-catalogue.md), [Deliverable C](../research/DELIVERABLE-C-STRATEGY-CATALOGUE.md).

Strategies available in `apex.strategies.factory` and run by the paper shadow:

| Strategy id | Family | Symbol | Timeframe | Status |
| --- | --- | --- | --- | --- |
| `T09_BTC_D1_CENT`, `T09_BTC_H4_CENT`, `T09_BTC_H1_CENT` | Donchian ensemble trend | BTCUSD | D1, H4, H1 | Shadow-only, exploratory |
| `P1_NZDJPY_SQZ_H4_STD` | Volatility squeeze breakout | NZDJPY | H4 | Shadow-only, exploratory |
| `P1_XAUUSD_T09_H4_CENT` | Donchian trend | XAUUSD | H4 | Shadow-only, exploratory |
| `P2_BTCUSD_ROC_H4_CENT` | Rate-of-change trend | BTCUSD | H4 | Shadow-only, exploratory |
| `P3_BTCUSD_VOLEXP_H4_CENT` | Volatility expansion | BTCUSD | H4 | Shadow-only, exploratory |
| `P3_USDJPY_ORBLON_M15_CENT_DSTFIX_BRK20`, `P3_USDJPY_ORBASIA_M15_STD` | Session opening-range breakout | USDJPY | M15 | Shadow-only, exploratory |
| `BTC_T09_H4_STOP3` | Portfolio replica | BTCUSD | H4 | Shadow-only |

Scalping detectors (`MOMENTUM_SCALP`, `EMA_PULLBACK`, `BREAKOUT_RETEST`, `MEAN_REVERSION_SCALP`, `LIQUIDITY_SWEEP`) are described in [09](09-multi-agent-scalping-approval-flow.md). They are experimental: none has validated out-of-sample evidence.

No strategy is in paper trading with broker orders, production candidate or production approved.
