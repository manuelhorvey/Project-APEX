# 06 Start, Stop and Kill Switch

## Start the paper shadow stack

The boot script starts the MT5 supervisor, then the shadow supervisor, then takes an off-box backup:

```bash
/workspace/apex-live-run/research/live/scripts/boot_start.sh
```

Or start each part:

```bash
cd /workspace/apex-live-run/research/live
./scripts/mt5_supervisor.sh start
./scripts/supervisor.sh start
./scripts/supervisor.sh status
```

Details, including reboot behaviour on a host without cron: [restart-boot-recovery.md](../runbooks/restart-boot-recovery.md).

Before relying on a start, check:

```bash
uv run apex status --shadow-dir /workspace/apex-shadow --json
uv run apex verify-ledgers --shadow-dir /workspace/apex-shadow --gist
```

## Start a production runtime shadow cycle

```bash
uv run apex run-shadow --config <runtime-config.yaml> --once
uv run apex run-shadow --config <runtime-config.yaml> --max-cycles 10 --poll-interval 60
```

Without `--once` or `--max-cycles`, `run-shadow` keeps cycling until the process is stopped.

## Stop safely

1. To stop new entries while leaving services running, engage the kill switch (below).
2. Stop the shadow supervisor and its worker:
   ```bash
   cd /workspace/apex-live-run/research/live && ./scripts/supervisor.sh stop
   ```
3. Stop the MT5 supervisor loop if required (`./scripts/mt5_supervisor.sh stop`). This leaves the terminal and bridge running.
4. Stop a foreground `apex run-shadow` with Ctrl+C or by terminating the process.
5. Preserve state: ledgers are append-only JSONL files. Verify them afterwards with `apex verify-ledgers`.
6. Check that no shadow worker remains: `./scripts/supervisor.sh status`.

Stopping APEX does not close positions held at the broker, because APEX holds none: it places no broker orders. Positions opened manually in MT5 are unaffected.

## Global kill switch (production CLI)

```bash
uv run apex kill-switch engage  --shadow-dir /workspace/apex-shadow --reason "<why>"
uv run apex kill-switch status  --shadow-dir /workspace/apex-shadow
uv run apex kill-switch release --shadow-dir /workspace/apex-shadow --reason "<resolution>"
```

`--flatten` closes recorded simulated/paper positions after engaging the halt. A corrupted kill-switch file is treated as engaged (fail closed). See [incident-response.md](../runbooks/incident-response.md#kill-switch).

Engine 02 has its own control script with `activate`, `status`, `clear` and `resume-book` actions; see the [live shadow runbook](../../research/live/README.md#live-safety-controls-wp-03--wp-04).

## Per-strategy suspension

```bash
uv run apex suspend <strategy_id> --shadow-dir /workspace/apex-shadow --reason "<why>" [--state SUSPEND|DISABLE]
uv run apex resume  <strategy_id> --shadow-dir /workspace/apex-shadow --reason "<reviewed>"
```

Suspensions are lifted only by an explicit manual `resume`.

The scalping layer has a separate in-memory per-strategy kill switch ([09](09-multi-agent-scalping-approval-flow.md#per-strategy-kill-switch)).

## Restart, disconnect and failure behaviour

- The legacy paper shadow service (`apexlive`) restores standalone books from stored and recently fetched bars, using each book's original warmup and the entry blocks recorded in its ledger. If a recorded bar cannot be recovered from the bar store or the feed, that book stops initializing. See [shadow restart recovery](../../research/live/README.md#restart-recovery).
- On restart, each ledger resumes from its verified tail. A ledger that fails verification is not resumed.
- A corrupt or tampered `risk_state.json` at startup engages the global kill switch (`RISK_STATE_CORRUPT_HALT`).
- If the MT5 feed is stale during market hours, decisions for that feed are suspended and the data-quality gate forces `NO_TRADE`.
- Kill-switch and suspension state are persisted under `<shadow_dir>/controls/` and survive restarts.
- The scalping strategy kill switch keeps its state in memory only; it resets when the process restarts.

## Demo trading runner supervisor (shipped disabled)

Once the owner approves demo trading per [demo-trading-enablement.md](../runbooks/demo-trading-enablement.md), `scripts/demo_runner_supervisor.sh` manages the full demo lifecycle without cron or systemd:

- **Start:** checks the demo configuration and the `mt5` (RPyC) dependency, then backs up `common.ini` (SHA-256 verified via `scripts/mt5_algotrading_ctl.py`), enables `[Experts] AllowLiveTrading=1 / Enabled=1`, restarts MT5 briefly and verifies `127.0.0.1:18812`, launches the isolated `18813` write bridge via `scripts/start_mt5_demo_write_bridge.sh`, and supervises `apex run-demo`.
- **Clean stop:** stops `apex run-demo`, stops the `18813` write bridge, and restores the exact original `common.ini` (AlgoTrading OFF) while leaving `18812` and `/workspace/apex-live-run` untouched.
- **Kill switch:** `./scripts/demo_runner_supervisor.sh kill-switch --config <cfg.yaml>` engages the global halt and flattens open demo positions via signed `reduce_only=True` broker closes.

**Signing key.** The configured key file (`APEX_RISK_SIGNING_KEY_FILE`, default `/workspace/apex-demo-live/secrets/risk_signing_key`) is authoritative for `scripts/demo_runner_supervisor.sh start` and `scripts/demo_runner_restart.sh`. Both use `scripts/demo_signing_key.sh` to load it and require the file to exist, be non-empty and have mode `600`. If an inherited `APEX_RISK_SIGNING_KEY` differs from the file, startup is refused before any change to MT5, the bridges or `common.ini`, and the error reports only the first 12 hexadecimal characters of each key's SHA-256 fingerprint. To restart with the file key, run the script with `env -u APEX_RISK_SIGNING_KEY`. A matching inherited key is accepted. The emergency `kill-switch` command emits a CRITICAL message on a mismatch but continues with the key file so an operator can still halt trading. Neither script prints the key.

See [demo-trading-operations.md](../runbooks/demo-trading-operations.md).
