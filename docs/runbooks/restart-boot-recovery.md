# Restart and Boot Recovery

## Restart the shadow stack

```bash
cd /workspace/apex-live-run/research/live
./scripts/supervisor.sh status
./scripts/mt5_supervisor.sh status
```

To restart: stop then start the MT5 supervisor, then the shadow supervisor.
Ledgers are append-only; on restart each ledger resumes from its verified tail.
A ledger that fails verification is not resumed (fail closed).

## Boot recovery

The host has no cron/systemd, so recovery after a reboot relies on
`research/live/scripts/boot_start.sh` (starts MT5 supervisor, shadow supervisor,
then an off-box backup) and on the 4-hourly health check, which restarts
services if needed and takes and verifies a backup.

After any reboot:
1. Run `boot_start.sh` if services are not running.
2. `uv run apex status --shadow-dir /workspace/apex-shadow --json`
3. `uv run apex verify-ledgers --shadow-dir /workspace/apex-shadow --gist`
4. Confirm the kill switch and suspension state are unchanged from before.

## Economic calendar refresh

After a reboot, start the independent calendar loop with
`research/live/scripts/calendar_refresh.sh start` from a `src/apex` checkout.
The existing boot script does not start it automatically. See
[the calendar runbook](economic-calendar.md).
