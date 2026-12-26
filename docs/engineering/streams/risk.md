# Stream 3 — Independent Risk Authority (`apex.risk`)

## Status

- **Branch:** `feat/apex-risk`
- **Owner files:** `src/apex/risk/**`, `tests/**/test_risk*.py`, `docs/engineering/streams/risk.md`
- **Architectural Layer:** Layer 5 (ADR-0005), strictly decoupled from `apex.strategies` and `apex.execution`.

## Architecture & Components

| Module | Responsibility |
| --- | --- |
| `apex.risk.interfaces` | Frozen protocols & dataclasses (`RiskAuthority`, `KillSwitch`, `KillSwitchState`, `RiskState`, `RiskStateStore`). |
| `apex.risk.reasons` | Canonical `RiskReasonCode(StrEnum)` for every approval, resize, owner limit, audit limit, and fail-closed halt. |
| `apex.risk.drawdown` | Pure-Python port of `apexbt.risk` (`DailyDrawdownTracker`, `RollingDrawdownBreaker`, `compute_atr`, `compute_ewma_vol_scale`, `trading_day_key`) with serialization for restart recovery. |
| `apex.risk.sizing` | Exact fixed-fractional sizing rounded strictly DOWN to `lot_step`, FX-to-USD conversion (fail-closed), broker `stops_level_points` minimum stop distance, notional & margin math. |
| `apex.risk.portfolio_sizing` | Shadow risk-budgeting allocator: default `equal_weight`, opt-in inverse-volatility and ERC / risk-parity weights, causal lookbacks, suspended-book zeroing. Authority caps remain independent. |
| `apex.risk.exposure` | Audit-requested CODE-14 portfolio controls: `ExtendedRiskLimits`, per-currency exposure caps, correlation/concentration cluster caps, and margin/effective-leverage caps against `BrokerProfile`. |
| `apex.risk.state` | `FileRiskStateStore`: atomic `temp + flush + fsync + os.replace`, `fcntl.flock` + `RLock`, SHA-256 tamper-evident integrity envelope, monotonic revision counter, fail-closed `RiskStateCorruptionError`. |
| `apex.risk.kill_switch` | `FileKillSwitch`: atomic, file-locked, tamper-evident global kill switch and per-strategy suspension with append-only `kill_switch_audit.jsonl`; fails closed (`global_halted=True`) on any file corruption. |
| `apex.risk.authority` | `IndependentRiskAuthority`: unconditional veto over `OrderIntent` -> signed `RiskDecision` (HMAC-SHA256), clock anomaly detection, structured JSON logging, `MetricsRegistry` counters/gauges, and `AlertDispatcher` hooks. |
| `apex.risk.ipc` | Standalone process / IPC / CLI entry point using stdlib only: Unix domain socket server (`RiskAuthorityServer`), fail-closed `RiskAuthorityClient` (implementing `RiskAuthority`), stdio JSON-RPC (`serve_stdio`), and `apex-risk` CLI subcommands. |

## Enforced Limits

### Owner-Ratified Limits (from `apex.config.RiskLimitsConfig`, parity with `apexbt.risk`)
- **Per-trade risk:** 1.0% of equity, fixed-fractional ATR sizing rounded DOWN to `lot_step`; skips below `min_lot` or when `min_lot` risk exceeds budget; supports approve-as-is or resize-down (`APPROVED_RESIZED`), never sizes up.
- **Reward-to-risk:** Minimum 1:2.5 when a target price is present (plus optional `require_target_for_rr=True` strict mode).
- **Concurrency:** Maximum 4 concurrent open positions.
- **Aggregate open risk:** Maximum 2.0% of equity across all open positions.
- **Daily drawdown halt:** 2.5% equity-based daily drawdown halt with configurable UTC rollover reset (default 22:00 UTC).
- **Rolling multi-day circuit breakers:** default soft-scaling at 6.0% over trailing 5 calendar days and 8.0% over trailing 20 calendar days. A breach applies a 0.5x risk multiplier to new entries (non-stacking if both windows breach). The multiplier resets when equity recovers or the prior peak rolls out of the window. Hard-halt mode remains available as an explicit opt-in. The 2.5% daily drawdown ceiling remains a hard halt.

### Audit-Requested Enterprise Limits (CODE-14)
- **Per-currency exposure cap:** Maximum aggregate open risk per base/quote currency (default 1.5% of equity).
- **Correlation / concentration cap:** Maximum aggregate open risk per asset/currency cluster (default 1.5% of equity; supports custom group overrides).
- **Margin & leverage check:** Enforces `max_margin_utilization_pct` (default 50%) and `max_effective_leverage` (default 20x, capped at `BrokerProfile.leverage`).
- **Stops level check:** Enforces `SymbolSpec.stops_level_points` minimum stop distance.
- **Fail-closed guarantees:** Missing symbol specs, missing FX rates, corrupted/tampered state or kill-switch files, clock regressions/naive timestamps, or unreachable IPC sockets all fail closed (reject or halt).

## Parity Verification

Golden reference outputs were generated directly from `research/gate3/harness/src/apexbt/risk.py` and verified in `tests/integration/test_risk_parity.py`:
- EURUSD exact sizing (2.50 lots) and floor rounding (1.51 lots)
- USDJPY JPY->USD conversion (1.50 lots)
- `MIN_LOT_EXCEEDS_BUDGET`, `MIN_RR_VIOLATION`, `STOPS_LEVEL_VIOLATION`
- `DailyDrawdownTracker` 2.5% halt and 22:00 UTC rollover reset
- `RollingDrawdownBreaker` hard-halt parity against `apexbt.risk` at 5D (4%) and 20D (6%), plus production soft-scale defaults at 5D (6%) and 20D (8%)
- `compute_atr` and `compute_ewma_vol_scale`

## Needs Contract Change (for Director Batching)

1. **`apex.config.RiskLimitsConfig`** (frozen): Consider adding optional fields for the audit-requested limits currently carried by `apex.risk.ExtendedRiskLimits` (`daily_reset_hour_utc`, `max_currency_risk_pct`, `max_correlated_risk_pct`, `max_margin_utilization_pct`, `max_effective_leverage`, `max_clock_skew_seconds`, `require_target_for_rr`).
2. **`apex.brokers.SymbolSpec`** (frozen): Currently stores `pip_size` and `stops_level_points` without an explicit `point_size` or `max_lot` field; `apex.risk` uses `point_size = pip_size * point_size_ratio` (default `0.1`). Adding optional `point_size` and `max_lot` to `SymbolSpec` would remove that convention assumption.
