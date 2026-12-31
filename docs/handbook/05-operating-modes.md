# 05 Operating Modes

| Mode | What runs | Data | Orders | Status |
| --- | --- | --- | --- | --- |
| Research / backtest | `apexbt` harness (`research/gate3/harness/`), `apex replay` | Historical local files | Simulated | Implemented, tested |
| Shadow / paper | Engine 02 `apexlive` (`research/live/`), `apex.runtime` via `apex run-shadow` | Live read-only Binance and MT5 data, or historical files | Simulated / paper only | Implemented, shadow-only |
| Scalping observation | `apex.scalping.ScalpingExecutionPipeline` with `ScalpingMode.OBSERVATION` | Live read-only MT5 quotes and bars supplied by the caller | None; decisions are recorded only | Implemented, tested; no CLI command |
| Scalping simulated | Same pipeline with `ScalpingMode.SIMULATED` | Caller-supplied snapshots | Submitted to the simulated broker through the OMS, only if approved and no circuit breaker is active | Implemented, tested |
| Demo orders | MT5 demo order routing | — | Broker orders | **Disabled.** Interlock, adapter skeleton and read-only bridge all block it. |
| Live (real money) | — | — | — | **Not supported.** |

## Configuration environments

`apex.config.Environment` accepts `research`, `shadow`, `paper_sim` and `demo`. There is no `live` value. Setting `environment: demo` does **not** enable broker orders: order routing is controlled separately by `execution_safety.live_broker_enabled` (default `False`), and `ApexPipeline` refuses to start if the interlock is in `LIVE_BROKER` mode or `live_broker_enabled` is true.

## Research / backtest

```bash
cd research/gate3/harness
uv sync --locked --extra dev --python 3.11
uv run --no-sync pytest
```

Replay historical bars through the production pipeline with a runtime config:

```bash
uv run --no-sync apex replay --config <runtime-config.yaml> --from 2026-06-02 --to 2026-06-15
```

The command prints a JSON summary (`cycles_run`, `total_signals`, `total_orders`, `total_fills`, `dq_blocks`, `risk_rejections`, `halted_cycles`, equity and `reconciliation_failures`). See [examples/runtime-replay.yaml](examples/runtime-replay.yaml). In simulated/replay mode, market orders decided on closed bar `t` are queued as `SUBMITTED` and filled at the open of bar `t+1` (matching `apexbt`/`apexlive` next-bar-open semantics, with no same-bar look-ahead).

## Shadow / paper

- Engine 02 `apexlive` is the running paper shadow. Its operations are in the [live shadow runbook](../../research/live/README.md); start and stop are summarized in [06](06-start-stop-kill-switch.md).
- `apex.runtime` runs the production pipeline in shadow mode:
  ```bash
  uv run --no-sync apex run-shadow --config <runtime-config.yaml> --once
  ```
  Each book's `data_source` selects `historical`, `binance` or `mt5` (read-only bridge). Ledger headers record `mode: LIVE_SHADOW_NO_ORDERS`.

## Scalping observation

The scalping layer is a Python library. It has no `apex` CLI command. A caller builds `MarketSnapshot` objects (live bid/ask, closed bars, spread, latency), constructs the scanner, the seven agents and the pipeline, and calls `run_pulse(...)`. In `OBSERVATION` mode the pipeline never submits orders, even to the simulated broker. Each decision is appended to the optional `audit_log_path` JSONL file. The first observation run on Dec 31, 2026 was driven by a local script outside the repository.

## Demo orders

The owner approved demo orders on the Exness MT5 demo only after every checkpoint of the scalping mission passes. Until the order path exists, is reviewed and is enabled deliberately, APEX cannot place demo orders. The enablement checklist is [paper-trading-enablement.md](../runbooks/paper-trading-enablement.md).

### Guarded MT5 demo runner (`broker_mode: demo`)

`ApexPipeline` and `apex run-demo --config <runtime-config.yaml>` support `broker_mode: demo` (paper/shadow `broker_mode: simulated` remains the default, and `apex run-shadow` refuses `broker_mode: demo`). Starting in `broker_mode: demo` requires **all four** guards simultaneously; missing any guard fails closed before any order is built:

1. `environment: demo` in the runtime config.
2. `ExecutionInterlock` enabled (`execution_safety.live_broker_enabled: true`) with a non-empty `execution_safety.owner_authorization_ref`.
3. `APEX_DEMO_ORDERS_ENABLED=1` in the process environment.
4. Pre-flight broker account verification confirming `trade_mode == DEMO` and `login` in `demo_execution.allowed_logins` on a non-18812 write-bridge port (default `18813`).

With `data_source: mt5`, the demo runner reads each book's bars, live ticks and
account information through the read-only RPyC bridge on `127.0.0.1:18812`
([details](02-mt5-wine-bridge.md#runtime-rpyc-feed-data_source-mt5)). Run it with
`uv run --frozen --extra mt5 apex run-demo --config <runtime-config.yaml>`.
The same eight-book profile can be observed safely with `apex run-shadow`:
keep `broker_mode: simulated` and `execution_safety.live_broker_enabled: false`,
and use a separate `monitoring.state_dir`.

**Strategy state in the demo loop.** The demo supervisor runs `apex run-demo --once` every poll, so each cycle starts a new process with fresh strategy instances. Because the shadow strategies keep causal state across bars, the demo loop rebuilds that state on every cycle: it replays each book's fetched window bar by bar on a fresh instance and uses the signal for the latest closed bar. Each book fetches at least 300 closed bars, and more where the strategy needs a longer history (`T09_BTC_H1_CENT` and `P2_BTCUSD_ROC_H4_CENT`: 1,500; `P3_BTCUSD_VOLEXP_H4_CENT`: 1,000; see `STRATEGY_LOOKBACK_BARS` in `src/apex/runtime/replay.py`). The data-quality gap scan still looks only at the most recent 300 bars. The per-book lookback applies to every series the loop fetches, including the extra timeframes fetched on the MT5 rpyc path (for example BTCUSD H1 and H4 next to BTCUSD D1). Before the follow-up fix, that rpyc fetch used the lookback of the last configured book (300 bars), so `T09_BTC_H1_CENT` received only 300 H1 bars, could not evaluate its 384-bar channel and emitted no signal, and `P2_BTCUSD_ROC_H4_CENT` received 300 H4 bars instead of 1,500.

In `demo` mode, approved entries route through `DemoExecutionCoordinator` -> `DefaultOrderManagementSystem` -> `Mt5DemoBrokerAdapter` with a durable hash-chained `OrderAuditLog`, live equity synced from broker snapshots, per-cycle reconciliation (broker truth wins) + `ProtectionVerifierAdapter` + `EmergencyProtectionController` (re-place SL first; if unconfirmed quickly, reduce-only flatten and halt entries), and reduce-only kill-switch flattening by broker ticket. Simulated bar-level stop/target exit checks (`_update_open_positions`) are skipped in `demo` mode so broker-side stops and broker snapshots remain the sole authority for demo position state.
