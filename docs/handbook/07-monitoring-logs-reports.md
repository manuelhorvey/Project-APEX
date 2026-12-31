# 07 Monitoring, Logs and Reports

Routine cadence and commands: [daily-operations.md](../runbooks/daily-operations.md).

## Status

```bash
uv run apex status --shadow-dir /workspace/apex-shadow --json
```

Exit code 0 means healthy; 1 means a ledger is invalid, the heartbeat or a feed is unhealthy, or the kill switch is engaged. The JSON includes `environment`, `execution_mode` (currently `SIMULATED`), `feeds`, `heartbeat`, per-ledger validity, `controls` (kill switch and suspensions), `risk_limits` and `calendar` settings.

## Files written by the shadow stack

Under `/workspace/apex-shadow/`:

| File | Content |
| --- | --- |
| `heartbeat.json` | Latest poll time, overall status, per-feed health, kill switch and suspensions |
| `ledgers/<CONFIG_ID>.jsonl` | Append-only SHA-256 hash-chained decision ledgers |
| `reports/latest_summary.{md,json}`, `reports/all_configs_summary.{md,json}` | Live results against pre-registered forecast bands, with alarms |
| `shadow.log` | Service log |

Under a runtime `monitoring.state_dir`: `ledgers/`, `challengers/`, `heartbeat.json`, `controls/`, and `risk_state.json` / `oms_state.json` when written.

## Logs

The production CLI writes structured JSON log lines to standard error, one object per line with `timestamp`, `level`, `service`, `logger` and `message`. Command results are printed as JSON on standard output. `observability.log_level` (default `INFO`) and `json_logs` (default `True`) control settings-level logging.

## Ledgers

Each ledger starts with a header record (book, strategy, symbol, timeframe, broker profile, `mode`) and chains every record to the previous hash. Verify chains and off-box anchors:

```bash
uv run apex verify-ledgers --shadow-dir /workspace/apex-shadow --gist
```

Never edit a ledger by hand. Backup and restore: [backup-restore.md](../runbooks/backup-restore.md).

## Drift alarms

Alarm meanings and actions are listed in [daily-operations.md](../runbooks/daily-operations.md#4-drift-against-pre-registered-forecasts).

## Scalping observation records

When `audit_log_path` is set, `ScalpingExecutionPipeline` appends one JSON object per decision with `event: SCALPING_DECISION`, timestamp, mode, symbol, strategy id, side, rank score, net expected value, net reward-to-risk, spread cost, `approved`, `confidence_score`, `mandatory_vetoes` and `circuit_breaker_active`.

Each pulse returns a `ScalpingDashboardSnapshot` with balance, equity, free margin, floating and daily P&L, open positions, symbols scanned, eligible and ineligible symbols, regimes, opportunities, approvals, rejections by reason, strategy health, circuit-breaker status and the agent-correlation report. There is no dashboard UI or CLI for it; the caller decides how to store or display the snapshot.

## Durable order audit log

`apex.execution.order_audit.OrderAuditLog` writes an append-only, SHA-256 hash-chained JSONL file for the demo order path. Pass the same instance as `audit_log=` to `DefaultOrderManagementSystem`, `Mt5DemoBrokerAdapter` and `DemoExecutionCoordinator`.

- OMS lifecycle events (`ORDER_CREATED`, fills, rejections) are mirrored to the file.
- The coordinator records entry, modify, close and verification-cycle requests, including failures.
- The adapter records `BROKER_CALL_BEFORE` before `order_check`, `order_send`, `close_position`, SL/TP modification and cancel, and `BROKER_CALL_AFTER`, `BROKER_CALL_REFUSED` or `BROKER_CALL_ERROR` afterwards, plus `ORDER_POST_SUBMIT_VERIFIED` and `POSITION_MODIFY_CONFIRMED`.

Each append is flushed and fsynced under a cross-process lock, so the evidence survives a process exit. `OrderAuditLog.verify()` detects edited, deleted or reordered records. `reconstruct_open_positions()` rebuilds open tickets, size and stops from the log alone, and `reconstruct_origins()` maps an MT5 comment (`apex:<id>`) or ticket back to the originating order, intent and strategy. `Mt5DemoBrokerAdapter` uses `reconstruct_origins()` to restore position ownership in every fresh demo cycle.

## Demo runner status and alert files

When running in `broker_mode: demo`, `ApexPipeline` writes three operational artifacts inside `monitoring.state_dir`:

- `status.json` (atomic JSON snapshot): broker mode, verified demo login, live equity and peak equity, kill-switch state, open broker position tickets, per-ticket protection statuses, emergency actions, economic-calendar status, `scalping_horizon_gate` status, feed health, and `order_audit_log_path`.
- `alerts.jsonl` (append-only, fsynced JSONL): structured alerts emitted on unprotected positions, emergency protection actions, reconciliation desyncs, stale or failed market-data feeds, stale/active economic-calendar halts, breaker/kill-switch trips, and kill-switch flatten operations.
- `order_audit.jsonl` (hash-chained, fsynced JSONL via `OrderAuditLog`): full pre/post broker request and response lifecycle evidence.

## Scalping Forward Paper-Tracker (Read-Only)

A standalone, strictly read-only forward paper-tracking daemon (`research/scalping/paper_tracker.py` with service script `research/scalping/scalp_paper_tracker.sh`) tracks the 10 frozen Round 2/3 scalping leaders (`research/scalping/paper_tracker_config.json`) on the live Exness demo feed (`127.0.0.1:18812`, **no orders**, never touches port `18813`).

- **Persistent hash-chained ledger:** `/workspace/apex-scalp-paper/paper_ledger.jsonl` (SHA-256 chain verified on every status check)
- **Start / restart / stop:** `bash research/scalping/scalp_paper_tracker.sh {start|restart|stop}`
- **Forward-tracking status summary (expectancy, PF, running DSR vs 0.95 bar):**
  ```bash
  bash research/scalping/scalp_paper_tracker.sh status
  ```

## Read-only MT5 feed telemetry

When the runtime uses the default RPyC feed (`data_source: mt5`),
`heartbeat.json` and, in demo mode, `status.json` include `feeds_by_book`
(data quality for each book and timeframe) and `readonly_market_snapshot`
(account login, trade mode, equity, terminal connection, latest ticks and read
errors). See [02 MT5 bridge](02-mt5-wine-bridge.md#runtime-rpyc-feed-data_source-mt5).
