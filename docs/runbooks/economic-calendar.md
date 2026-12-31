# Economic Calendar Runbook

APEX keeps the scheduled macro-event calendar in a local snapshot. The runtime
and scalping layers block new entries when it is missing, corrupt, stale (default
24 hours) or outside its weekly coverage. See
[economic calendar](../engineering/economic-calendar.md) for configuration.

## Install and start

There is no cron on the APEX box. Run the standalone loop from a checkout of
`develop` that contains this feature:

```bash
cd /path/to/Project-APEX
uv sync --locked
research/live/scripts/calendar_refresh.sh start
research/live/scripts/calendar_refresh.sh status
```

The loop checks every 30 minutes and the CLI normally downloads every
four hours, with a strict minimum of one hour between attempts. It is independent
of the shadow and MT5 supervisors.

The script uses `$APEX_PYTHON`, then the checkout's `.venv/bin/python`, then
`python3`. Override the snapshot with `APEX_CALENDAR__SNAPSHOT_PATH`; the loop,
runtime and scalping processes must use the same value. Default:
`/workspace/apex-calendar/snapshot.json`.

For a single check:

```bash
research/live/scripts/calendar_refresh.sh once
```

After a host reboot, start the loop again. On a host where an operator later
updates the boot procedure, add
`research/live/scripts/calendar_refresh.sh start` to that procedure. The loop
does not survive a reboot by itself.

## Monitor

```bash
.venv/bin/apex calendar status --symbol XAUUSD
tail -n 50 /workspace/apex-calendar/calendar-refresh.log
```

Check `status`, `age_seconds`, `coverage_end` and `upcoming_events`. An empty
upcoming high-impact list can be valid for a quiet or holiday week; verify that
the snapshot status is `HEALTHY`.

## Stop

```bash
research/live/scripts/calendar_refresh.sh stop
```

Stopping the loop does not delete the snapshot. New entries are blocked once the
snapshot becomes stale. Do not delete or manually edit a snapshot to unblock
trading.

## Troubleshoot

| Symptom | Action |
| --- | --- |
| `MISSING` | Run `apex calendar refresh`, then start the loop. Check that all processes use the same path. |
| `STALE` by age | Check the loop status and log. A failed refresh never makes old data fresh. |
| `STALE` at the weekly rollover | The ForexFactory week starts Sunday 00:00 US Eastern (05:00 UTC in winter, 04:00 UTC in summer). Wait for the next permitted refresh to obtain the new week. Until then entries remain blocked. |
| HTTP 429, 5xx or timeout | Do not bypass the limit. The loop retries on later checks, no sooner than one hour after the previous attempt. |
| `MALFORMED` or hash mismatch | Run a refresh. If a valid cached download exists, it restores the snapshot with the original refresh time. |
| Download cache unreadable | Confirm from the log that at least one hour has passed since the last download, move `snapshot.json.cache.json` aside, and refresh. |
| `CONFLICT` on historical data | The historical bar is earlier than the current snapshot. Use an archived calendar, or set `calendar.enabled: false` only for historical testing. |
| Source usage is no longer permitted | Stop the loop and configure an authorised alternative snapshot in the same canonical JSON format. Keep the fail-closed gate enabled. |

The runtime calendar gate affects entries only; it does not flatten existing
positions.
