# 12 Troubleshooting and Recovery

Recovery runbooks: [incident-response.md](../runbooks/incident-response.md), [restart-boot-recovery.md](../runbooks/restart-boot-recovery.md), [backup-restore.md](../runbooks/backup-restore.md). This page adds diagnostics and does not replace them.

General order: contain, preserve evidence, diagnose, recover, record.

## MT5 terminal not logged in (`connected=False`)

- **Symptoms:** FX, metals and other MT5 books stop receiving bars; `feed_health.mt5.ok = false`; `/workspace/mt5/logs/mt5_supervisor.log` logs `terminal is disconnected from broker; bridge left running` (older supervisors repeatedly logged `bridge HUNG on port 18812 (read probe failed); killing and restarting`); the health probe reports `terminal reports connected=False`.
- **Likely cause:** the MT5 terminal is running but not authorized on the broker server, for example after the terminal restarted. Seen on Dec 30–31, 2026 ([02](02-mt5-wine-bridge.md#incident-mt5-restart-without-login-dec-30-2026)).
- **Diagnose:**
  ```bash
  cd research/live && uv run --no-sync python -m apexlive.mt5_client --health-check
  iconv -f utf-16 -t utf-8 /workspace/mt5/terminal-data/logs/$(date -u +%Y%m%d).log | grep -i authoriz | tail
  tail -n 20 /workspace/mt5/logs/mt5_supervisor.log
  ```
- **Safe recovery:** log the terminal back in to the demo account (the bridge `initialize` call can log in with `APEX_MT5_INVESTOR_PASSWORD` from the environment). Then rerun the health probe and `apex status`. Restarting the bridge alone does not log the terminal in.
- **Manual intervention:** required if the login fails, the password is missing from the environment, or the broker server cannot be reached.

## Bridge hung or unreachable

See [incident-response.md](../runbooks/incident-response.md#bridge-hang). If Wine itself is missing after a box replacement, see [Missing Wine](../runbooks/restart-boot-recovery.md#missing-wine). If the port is not listening, `mt5_supervisor.sh ensure` starts the bridge. Never enable order functions to test the bridge.

## Invalid credentials

The bridge returns `stage: login` with `APEX_MT5_INVESTOR_PASSWORD not set` when a login is requested without the variable, or the MT5 `last_error` when the login is rejected. Fix the environment; never write the password to a file.

## Missing symbols

Check `symbol_info` through the bridge and the broker profile's canonical-to-broker mapping ([04](04-broker-profiles.md)). A symbol absent from the profile cannot be sized from profile specs.

## Market-data interruptions

See [incident-response.md](../runbooks/incident-response.md#feed-outage). Weekend and holiday closures for FX and metals are expected. Crypto is 24/7.

## Abnormal spreads

The scalping scanner marks symbols ineligible with `SPREAD_CAP_EXCEEDED`, `SPREAD_EXPANSION` or `SPREAD_TOO_WIDE_FOR_ATR`. Execution Intelligence can veto with `EXEC_COSTS_ERODE_EXPECTANCY`. Runtime pre-trade spread caps apply only when `pretrade_hygiene` is enabled.

## Economic calendar missing or stale

Runtime cycles record `calendar_status` as `CALENDAR_NOT_CONFIGURED`, `CALENDAR_HEALTHY`, `CALENDAR_MISSING`, `CALENDAR_STALE` or `CALENDAR_MALFORMED`. Runtime and scalping use the shared default snapshot by default and block new entries when it is missing, corrupt, older than 24 hours or outside its weekly coverage. Recovery steps are in the [calendar runbook](../runbooks/economic-calendar.md#troubleshoot).

## Risk authority rejection

Risk rejections appear in ledgers and, for scalping, in `mandatory_vetoes` prefixed `RISK_AUTHORITY:`, for example `MAX_POSITIONS_REACHED`. Check open positions, aggregate risk and drawdown state. Do not loosen limits; configuration cannot exceed the charter ceilings.

## Order submission failures

Broker order submission is disabled, so broker submission failures cannot occur through APEX. Simulated submission failures and OMS vetoes are logged; scalping records `OMS_VETO:...`.

## Reconciliation mismatches

`DefaultReconciler` reports mismatches, including `UNPROTECTED_POSITION`. For trade-management protection failures, follow [incident-response.md](../runbooks/incident-response.md#trade-management-unprotected-or-unverifiable-position-adr-0007).

## Corrupt state

A corrupt `risk_state.json` engages the kill switch at startup (`RISK_STATE_CORRUPT_HALT`). A corrupt kill-switch file is treated as engaged. Investigate before releasing.

## Ledger mismatch

See [incident-response.md](../runbooks/incident-response.md#ledger-mismatch) and [backup-restore.md](../runbooks/backup-restore.md).

## Unexpected process termination

The shadow supervisor restarts the worker 10 s after it exits. After a host reboot, follow [restart-boot-recovery.md](../runbooks/restart-boot-recovery.md).

## Configuration errors

`apex check-config` exits 2 for a missing, unparsable or invalid settings file, an unsupported `schema_version`, or a secret key in the file. Runtime config errors make `run-shadow` and `replay` exit with code 2; other APEX errors exit 1.

## Runtime reports "RPyC feed requires the 'mt5' extra"

Install RPyC into the runtime environment with `uv sync --frozen --extra mt5`,
or run the command with `uv run --frozen --extra mt5`. A plain `uv run --frozen`
synchronizes the environment without optional extras.

## FX or gold book blocked by `DQ_GAP_OPEN_MARKET` after a holiday

The data quality gate checks the whole history fetched for the book (300 closed
bars by default). A historical gap remains a block until that gap leaves the
history. The gate recognizes normal weekends and holiday closures whose two ends
are both listed holiday dates. It also reads the committed broker holiday
calendar at src/apex/data/broker_holiday_calendar.json. That file lists the
Christmas 2026 closure from Thursday 24 December to Sunday 27 December, the
New Year closure from 31 December 2026 to Sunday 3 January 2027, and gold's
early close at 16:00 GMT on Friday 27 November 2026. A gap matches a listed
closure only when the previous bar opens at or after the listed close and the
next bar opens inside the listed reopen window. Any other gap stays
DQ_GAP_OPEN_MARKET. During a listed closure, staleness does not treat the
closed market as a stale feed. Check the exact timestamps with
`apex.data.quality.validate_bars` before changing any session rule.
