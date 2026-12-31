# Demo Trading Operations Runbook

Daily operations, monitoring, kill-switch handling, and recovery for the
always-on APEX MT5 DEMO runner (`scripts/demo_runner_supervisor.sh`).

## Routine Commands

| Action | Command |
| --- | --- |
| Status | `./scripts/demo_runner_supervisor.sh status` |
| Start | `./scripts/demo_runner_supervisor.sh start --config <cfg.yaml> --poll-interval 60` |
| Restart after reboot (loads the mode-600 key file) | `./scripts/demo_runner_restart.sh --config <cfg.yaml> --poll-interval 60` |
| Clean stop (restores `common.ini`, stops 18813) | `./scripts/demo_runner_supervisor.sh stop` |
| Emergency halt + reduce-only flatten | `./scripts/demo_runner_supervisor.sh kill-switch --config <cfg.yaml>` |

## Artifacts & Monitoring

Inside `monitoring.state_dir`:

- **`heartbeat.json`**: updated every cycle with `timestamp_utc`, `equity_usd`,
  `halted`, `reconciliation_ok`, and per-symbol feed status.
- **`status.json`**: full live snapshot including verified `account_login`,
  `open_positions`, `protection_statuses`, `emergency_actions`,
  `calendar_status`, `scalping_horizon_gate`, and `order_audit_log_path`.
- **`alerts.jsonl`**: append-only fsynced operational alerts covering:
  - `unprotected_position` / `emergency_protection` (ADR-0007 SL re-place or flatten+halt)
  - `reconciliation_desync` (broker vs OMS mismatch — broker truth wins, entries halted)
  - `stale_feed` (DQ blocked one or more symbols)
  - `stale_calendar` (economic calendar stale > 24h or active high-impact window)
  - `breaker_trip` / `kill_switch_flatten`
- **`order_audit.jsonl`**: hash-chained fsynced order lifecycle log
  (`OrderAuditLog`). Verify integrity at any time with
  `OrderAuditLog(path).verify()`.

## Coexistence with Read-Only Bridge (18812) and Shadow Engine

- The demo write bridge binds strictly to `127.0.0.1:18813` and refuses `18812`.
- `/workspace/apex-live-run` (the running paper shadow engine) and `18812` are
  never stopped or modified by `demo_runner_supervisor.sh`.
- Enabling or restoring AlgoTrading restarts the Wine MT5 terminal briefly
  (~10 seconds) and immediately probes `18812` to confirm re-login.

## Incident Response

1. **Unprotected position alert:** `EmergencyProtectionController` automatically
   attempts to re-place the protective SL up to `max_replace_attempts` within
   `verification_timeout_seconds`; if unconfirmed, it executes a signed
   `reduce_only=True` flatten targeting the broker ticket and halts new entries.
   Inspect `alerts.jsonl` and `order_audit.jsonl` before resuming.
2. **Reconciliation desync:** New entries halt automatically. Compare
   `status.json` against broker positions on `18812`; broker truth wins.
3. **Stale economic calendar:** Refresh via `apex calendar refresh` (see
   [economic-calendar.md](economic-calendar.md)).
4. **Full emergency stop:** Run `kill-switch` followed by `stop` and confirm
   0 open positions and `trade_allowed == False`.

## Live read-only market data

The runner reads bars, ticks and account information from the RPyC bridge on
`127.0.0.1:18812`. The supervisor runs each cycle with
`uv run --frozen --extra mt5`. Check `feeds_by_book` and
`readonly_market_snapshot` in the state directory's `status.json`.
See [02 MT5 bridge](../handbook/02-mt5-wine-bridge.md#runtime-rpyc-feed-data_source-mt5)
for a read-only probe.

## Signing key file

The demo write bridge and the runner must share `APEX_RISK_SIGNING_KEY`.
Store it at `/workspace/apex-demo-live/secrets/risk_signing_key` with mode
`600`. `scripts/demo_runner_supervisor.sh` and `scripts/demo_runner_restart.sh`
always load that file and never print it.

The configured key file (`APEX_RISK_SIGNING_KEY_FILE`, default `/workspace/apex-demo-live/secrets/risk_signing_key`) is authoritative for `scripts/demo_runner_supervisor.sh start` and `scripts/demo_runner_restart.sh`. Both use `scripts/demo_signing_key.sh` to load it and require the file to exist, be non-empty and have mode `600`. If an inherited `APEX_RISK_SIGNING_KEY` differs from the file, startup is refused before any change to MT5, the bridges or `common.ini`, and the error reports only the first 12 hexadecimal characters of each key's SHA-256 fingerprint. To restart with the file key, run the script with `env -u APEX_RISK_SIGNING_KEY`. A matching inherited key is accepted. The emergency `kill-switch` command emits a CRITICAL message on a mismatch but continues with the key file so an operator can still halt trading. Neither script prints the key.

The kill switch also loads the key file, so it works after a reboot:

```bash
./scripts/demo_runner_supervisor.sh kill-switch --config /workspace/apex-demo-live/demo-436921728.yaml
./scripts/demo_runner_supervisor.sh stop
```

The AlgoTrading controller uses
`/workspace/mt5/terminal-data/Config/common.ini`.
