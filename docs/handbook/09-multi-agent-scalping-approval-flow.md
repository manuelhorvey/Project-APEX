# 09 Multi-Agent Scalping Approval Flow

Status: **implemented** and **tested** as a Python library (`src/apex/scalping`, [ADR-0009](../decisions/0009-autonomous-scalping-layer.md)). Observation mode is the default. There is no CLI command, and no broker order path. No scalping strategy has validated out-of-sample evidence across Round 1 (`0 / 85` on Exness Pro) or Round 2 (`0 / 320` across Exness Standard, Pro, Raw Spread, and Zero; `42,975` cumulative trials — see [`research/scalping/results_r2/RESULTS_R2.md`](../../research/scalping/results_r2/RESULTS_R2.md)), so `QuantitativeValidationAgent` rejects every setup (`0` approved pairs in `evidence_registry.json`).

## Flow

```mermaid
flowchart TD
  S[Market snapshots<br/>live bid/ask, closed bars] --> P[PulseScanner<br/>eligibility + setups + cost-adjusted expectancy]
  P --> C{Circuit breakers}
  P --> A1[1 Market Intelligence]
  P --> A2[2 Strategy Specialist]
  P --> A3[3 Quantitative Validation]
  P --> A4[4 Execution Intelligence]
  P --> A5[5 Risk Authority<br/>IndependentRiskAuthority]
  P --> A6[6 Adversarial Reviewer]
  A1 --> A7[7 Final Approval Coordinator]
  A2 --> A7
  A3 --> A7
  A4 --> A7
  A5 --> A7
  A6 --> A7
  A7 -->|approved, SIMULATED mode, no breaker| O[OMS -> simulated broker]
  A7 -->|otherwise| N[NO TRADE recorded]
  C -->|active| N
```

## 1. Scan

`PulseScanner` checks each symbol for eligibility: enough bars (`min_bars` 25), feed age (`max_feed_age_seconds` 30), latency (`max_latency_ms` 500), news blackout, rollover blackout, per-symbol spread caps, spread expansion versus recent average (`max_spread_ratio_vs_avg` 2.0), minimum volatility and spread relative to ATR (`max_spread_to_atr_ratio` 0.25). When equity and sizing specs are supplied, symbols whose minimum lot would exceed the risk budget are marked `MIN_LOT_EXCEEDS_RISK`.

Default universe (`DEFAULT_SCALPING_UNIVERSE`, 41 symbols): 28 FX pairs, XAUUSD, XAGUSD, USOIL, UKOIL, XNGUSD, BTCUSD, ETHUSD, US30, US500, USTEC, DE30, UK100 and JP225.

Setup detectors (strategy ids `SCALP_<KIND>_<TIMEFRAME>`):

| Kind | Idea |
| --- | --- |
| `MOMENTUM_SCALP` | Strong body and 3-bar rate of change of at least 1.1 ATR, closing beyond the previous bar's extreme |
| `EMA_PULLBACK` | EMA8/EMA21 trend, pullback touching EMA8 and closing back in trend direction |
| `BREAKOUT_RETEST` | Break of a 12-bar box followed by a retest that holds |
| `MEAN_REVERSION_SCALP` | Range regime only; 20-bar z-score beyond ±1.8 with a reversal candle |
| `LIQUIDITY_SWEEP` | Sweep beyond a 10-bar swing high/low and close back inside |

Stop distance is the larger of `1.2 * ATR` and `4 * spread`; the target is `2.8` times the stop distance.

## 2. Cost-adjusted expectancy

`compute_cost_adjusted_expectancy` subtracts spread, round-turn commission and round-turn slippage from the setup. It marks the setup non-positive on invalid inputs, net reward-to-risk below `min_net_rr` (2.5), cost-to-reward above `max_cost_to_reward_ratio` (0.35), or non-positive net expected value. The default win-probability estimate is a scanner assumption (`default_win_prob` 0.36), not a measured win rate. Opportunities are ranked, and negative-expectancy ones are down-ranked.

## 3. Seven agents

| Agent | Role | Mandatory veto examples |
| --- | --- | --- |
| 1 Market Intelligence | Market structure and regime | weak structure, counter macro trend |
| 2 Strategy Specialist | Setup validity and gross reward-to-risk (minimum 2.5) | invalid setup |
| 3 Quantitative Validation | Out-of-sample evidence for the strategy and symbol | `QUANT_NO_OOS_EVIDENCE` |
| 4 Execution Intelligence | Live spread, hygiene caps, latency, calendar | `EXEC_CALENDAR_SNAPSHOT_UNCONFIGURED`, `EXEC_COSTS_ERODE_EXPECTANCY` |
| 5 Risk Authority | Delegates to `IndependentRiskAuthority`; checks strategy suspension and opposite positions | `MAX_POSITIONS_REACHED`, `RISK_OPPOSITE_POSITION_EXPLICIT_CLOSE_REQUIRED`, `RISK_STRATEGY_SUSPENDED:...` |
| 6 Adversarial Reviewer | Looks for reasons not to trade | chasing overextension, exhaustion, nearby barriers |
| 7 Final Approval Coordinator | Combines the six assessments | missing or duplicate role |

Each assessor records the `feature_inputs` it used. `AgentCorrelationTracker` reports pairwise verdict agreement, score correlation and feature overlap.

Agent 3 requires, per strategy and symbol: at least 30 out-of-sample trades, deflated Sharpe ratio at least 0.95, profit factor above 1.0, positive net expectancy, and a win rate strictly between 0 and 1.

Agent 4 requires a fresh economic-calendar provider by default (`require_calendar_provider=True`). Unless the caller passes a provider, it uses the shared default snapshot written by `apex calendar refresh` ([calendar runbook](../runbooks/economic-calendar.md)). A missing, stale or malformed snapshot blocks approval.

Agent 7 approves only when all six distinct roles are present, no assessment vetoes or fails to approve, the risk decision is approved, and the summed confidence is at least `min_confidence_score` (70). Confidence never overrides a mandatory veto. `NO TRADE` is a valid outcome.

## 4. Capital-aware sizing and execution

Before multi-agent evaluation, `ScalpingExecutionPipeline` passes live equity and symbol sizing specs to `PulseScanner.scan()` and sizes every candidate `OrderIntent` through `size_position_from_equity()`. If the broker minimum lot exceeds the per-trade risk budget (1% charter ceiling), the setup is skipped with `MIN_LOT_EXCEEDS_RISK` and recorded in the audit log (`SCALPING_SIZING_SKIPPED`); the pipeline never rounds up to `0.01` lots.

Approved intents carry `correlation_id` prefix `horizon:SCALPING`. They are submitted only when the pipeline mode is `SIMULATED`, the circuit breaker is inactive, the record is approved, a risk decision exists and an OMS is configured. Exits use explicit reduce-only close intents (`build_reduce_only_close_intent`). Order and protection verification and broker reconciliation are delegated to `ProtectionVerifierAdapter`, `EmergencyProtectionController` and `DefaultReconciler` against the simulated broker.

## Per-strategy kill switch

`StrategyKillSwitch` suspends a strategy after 4 consecutive losses, when strategy drawdown reaches 25 USD, or when rolling expectancy over the last 12 trades is negative after at least 8 trades (defaults of `StrategyKillSwitchConfig`). State is in memory. If a risk `KillSwitch` is attached, the suspension is also recorded there. The class has no resume method.

## Circuit breakers

`CircuitBreakerMonitor` marks the cycle active, blocking simulated submission, on: MT5 disconnected, stale feed, spread expansion (no eligible symbols), excessive latency, reconciliation discrepancy, unverified sizing (equity at or below zero), unconfirmed protective stops, daily loss of 2.5% or more, 5-day drawdown of 4% or more or 20-day drawdown of 6% or more, or unhealthy agent infrastructure.
