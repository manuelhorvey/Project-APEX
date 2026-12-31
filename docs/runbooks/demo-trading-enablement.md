# Demo Trading Enablement Runbook (Exness Pro Demo 436921728)

This runbook governs enabling automated MT5 **DEMO** order execution for the
8-book Exness Pro intraday/swing portfolio (`exness_pro_demo_8book`) on
account `436921728` (`Exness-MT5Trial9`, Pro, USD, hedging mode, unlimited
leverage). **Real-money trading is never supported.**

## Prerequisites & Owner Approvals

Every item below must be satisfied before running `start`:

1. **Micro-order verification passed (items 8, 9, 10) — DONE:** The owner-approved
   one-time BTCUSD 0.01-lot test order rerun passed items 8, 9 and 10 at
   09:51 GMT on 31 December 2026 (PR #73, `2d3e1a6`;
   [rerun report](../verification/mt5-demo-micro-order-rerun-2026-12-31.md)).
   Order tracking/reconciliation, stop-loss placement/modification and
   emergency reduce-only flatten+halt were all verified. This approval covered
   only that test; continuous demo trading still needs the separate approval below.
2. **Explicit owner approval for continuous demo trading:** Record a unique
   `owner_authorization_ref` (e.g. `owner-approval-2026-12-31-demo-runner-436921728`)
   citing the owner's authorization message.
3. **Read-only 18812 feed compatibility:** `data_source: mt5` uses RPyC on
   `127.0.0.1:18812` by default. Confirm the bridge is up and run the read-only
   probe in [handbook 02](../handbook/02-mt5-wine-bridge.md#runtime-rpyc-feed-data_source-mt5).
4. **Dry-run sign-off:** Both the fake-MT5 historical replay and the live
   read-only simulated-broker dry run have completed. The 15-minute live run on
   31 December 2026 had no halts and clean reconciliation, but NZDJPY H4 and
   XAUUSD H4 were blocked by historical holiday gaps
   ([report](../verification/demo-runner-dry-run-2026-12-31.md#repeated-dry-run-b--built-in-rpyc-feed-15-minutes)).
   The owner should accept that these two books will not trade while blocked,
   or approve a separate change to the session rules.
5. **Account & risk invariants confirmed:**
   - Account login `436921728`, `trade_mode == 0` (DEMO), 0 unexpected open positions.
   - Charter limits intact: 1% per trade, 2% aggregate open risk, ADR-0012 3.5%
     min-lot exception (max 1 concurrent, non-scalping only), hard 2.5% daily /
     4% 5-day / 6% 20-day drawdown halts, max 4 concurrent positions, no opposite
     positions on the same symbol, max 2 same-direction `BTCUSD` positions.
   - Trade management OFF (`trade_management_enabled: false`, PR #61).
   - USDJPY Asian ORB excluded; scalping horizon vetoed by
     `research/scalping/evidence_registry.json`.

## Step-by-Step Enablement

### 1. Prepare runtime config (outside git or in operator state dir)

Copy [demo-exness-pro-436921728.yaml](../handbook/examples/demo-exness-pro-436921728.yaml)
to an operator path (e.g. `/workspace/apex-demo-live/demo-436921728.yaml`) and set:

- `broker_mode: demo`
- `mt5_feed.protocol: rpyc`
- `execution_safety.live_broker_enabled: true`
- `execution_safety.owner_authorization_ref: "<owner-approval-ref>"`
- `demo_execution.allowed_logins: [436921728]`
- `monitoring.state_dir: /workspace/apex-demo-live/state`

Never store passwords, tokens, or signing keys in the YAML file.

### 2. Store the signing key and export required environment guards

Generate the signing key once, store it in a file only the box user can read,
and never print, log, or commit it:

```bash
mkdir -p /workspace/apex-demo-live/secrets
chmod 700 /workspace/apex-demo-live/secrets
python3 -c 'import secrets, pathlib; p = pathlib.Path("/workspace/apex-demo-live/secrets/risk_signing_key"); p.write_text(secrets.token_hex(32)); p.chmod(0o600)'
```

The configured key file (`APEX_RISK_SIGNING_KEY_FILE`, default `/workspace/apex-demo-live/secrets/risk_signing_key`) is authoritative for `scripts/demo_runner_supervisor.sh start` and `scripts/demo_runner_restart.sh`. Both use `scripts/demo_signing_key.sh` to load it and require the file to exist, be non-empty and have mode `600`. If an inherited `APEX_RISK_SIGNING_KEY` differs from the file, startup is refused before any change to MT5, the bridges or `common.ini`, and the error reports only the first 12 hexadecimal characters of each key's SHA-256 fingerprint. To restart with the file key, run the script with `env -u APEX_RISK_SIGNING_KEY`. A matching inherited key is accepted. The emergency `kill-switch` command emits a CRITICAL message on a mismatch but continues with the key file so an operator can still halt trading. Neither script prints the key.
 Demo mode refuses to start a
pipeline with a process-local random key, because the write bridge verifies
signatures with the shared `APEX_RISK_SIGNING_KEY`.

```bash
export APEX_DEMO_ORDERS_ENABLED=1
export APEX_MT5_DEMO_ALLOWLIST_LOGINS=436921728
```

After a box reboot, restart without retyping the key:

```bash
./scripts/demo_runner_restart.sh \
  --config /workspace/apex-demo-live/demo-436921728.yaml \
  --poll-interval 60
```

### 3. Start via the supervisor

```bash
./scripts/demo_runner_supervisor.sh start \
  --config /workspace/apex-demo-live/demo-436921728.yaml \
  --poll-interval 60
```

Before changing anything, the supervisor installs/checks the `mt5` extra and
refuses a configuration that is disabled or lacks an owner authorization or
allow-list. The supervisor atomically backs up `common.ini` (with SHA-256 manifest), sets
`[Experts] AllowLiveTrading=1` and `Enabled=1`, performs a brief MT5 terminal
restart and re-login via `127.0.0.1:18812`, starts the isolated write bridge
on `127.0.0.1:18813` via `scripts/start_mt5_demo_write_bridge.sh`, and launches
the `apex run-demo` loop.

### 4. Post-start verification

```bash
./scripts/demo_runner_supervisor.sh status
cat /workspace/apex-demo-live/state/status.json
```

Confirm:
- `runner_up=true`, `write_bridge_18813=true`, `readonly_bridge_18812=true`.
- `status.json` shows `broker_mode: "demo"`, `account_login: 436921728`,
  `reconciliation_ok: true`, `halted: false`, `scalping_horizon_gate.allowed: false`.
- `/workspace/apex-shadow/heartbeat.json` remains `overall_status: "OK"`.

## Immediate Rollback

```bash
# Optional: flatten all open demo positions via reduce-only closes first
./scripts/demo_runner_supervisor.sh kill-switch \
  --config /workspace/apex-demo-live/demo-436921728.yaml

# Stop runner, stop 18813 write bridge, restore original common.ini (AlgoTrading OFF)
./scripts/demo_runner_supervisor.sh stop
unset APEX_DEMO_ORDERS_ENABLED
```

Verify `write_bridge_18813=false`, `readonly_bridge_18812=true`, and
`terminal_info().trade_allowed == False`.
