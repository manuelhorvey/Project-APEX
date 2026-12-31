# Restart and Boot Recovery

## One recovery command

The box has no systemd or cron that we control. After a reboot, or when the
15-minute alert routine finds a service down, run:

```bash
/workspace/apex-wt-boot-recovery/scripts/apex_boot_recover.sh
```

Use the checkout that contains the script. After this change is merged, the
demo runner source checkout is `/workspace/apex-demo-runner-src`, so the
command is:

```bash
/workspace/apex-demo-runner-src/scripts/apex_boot_recover.sh
```

The script is idempotent and takes a lock, so repeated runs do not start a
second copy of anything. It restores services in this order:

1. Wine installation if missing, then MT5 terminal, demo login through the read-only bridge, and `127.0.0.1:18812`.
   Login uses `APEX_MT5_INVESTOR_PASSWORD` and never prints it. It waits until
   the terminal is connected, the login is 436921728, and equity is above 0.
2. Production shadow supervisor from `/workspace/apex-live-run/research/live`,
   state in `/workspace/apex-shadow`.
3. Calendar refresh loop from `/workspace/apex-calendar/service`.
4. Scalping paper tracker from `/workspace/apex-wt-scalp-r3`, ledger
   `/workspace/apex-scalp-paper`.
5. Demo runner via `scripts/demo_runner_restart.sh`, loading
   `/workspace/apex-demo-live/secrets/risk_signing_key`. It starts only if the
   runner is not already running and the demo config is `broker_mode: demo`.
   If an inherited `APEX_RISK_SIGNING_KEY` differs from the key file, recovery
   refuses to start the demo runner and reports fingerprints only.
   Recovery sets `APEX_DEMO_RESTART_MT5=0` so it does not restart the terminal
   again after login.

## Missing Wine

Before starting MT5, boot recovery runs `scripts/apex_wine_recover.py ensure`.
If `/opt/wine-devel/bin/wine` and `wineserver` exist, it does nothing else.
If either is missing, it verifies the SHA-256 checksum of the persistent snapshot
in `/workspace/mt5/wine-persistent/`, installs any recorded dependency packages
that are missing using `apt-get` (which needs network access), and restores
`/opt/wine-devel`. An incomplete existing installation is moved aside to
`/opt/wine-devel.incomplete`. Writing to `/opt` uses non-interactive `sudo`.
If the snapshot is absent or corrupt, or restoration fails, boot recovery exits
before starting the terminal.

Create or refresh the snapshot while Wine is working, and refresh it after
upgrading Wine:

```bash
python3 /workspace/apex-demo-runner-src/scripts/apex_wine_recover.py save
```

The snapshot contains `wine-devel.tar.gz` (about 520 MB for Wine 11.23) and
`manifest.json`, which records the checksum, Wine version, foreign architectures
and installed Wine dependency and recommended packages. It does not contain the
Wine prefix, terminal data or passwords, and it is not stored in Git. Dependency
packages themselves are not cached; they are downloaded from configured apt
repositories during recovery. Host scripts continue to use
`/opt/wine-devel`.

## MT5 auto-login

`scripts/mt5_readonly_login.py` logs the demo account in through the read-only
bridge. `scripts/mt5_algotrading_ctl.py enable` calls it before returning, both
when the terminal is restarted and when it is not. The demo supervisor therefore
does not start the first cycle until the connection is verified and equity is
above 0.

If the terminal is disconnected or broker equity is not positive, the demo
runner treats the cycle as feed unavailable: it alerts, skips new entries, and
does not engage the equity-drift kill switch. Genuine equity drift, where broker
equity is positive and differs from local equity, still halts.

## Shadow-only restart

The older shadow boot script remains
`/workspace/apex-live-run/research/live/scripts/boot_start.sh`. It starts the
MT5 supervisor and the shadow supervisor only. It does not start the calendar
loop, the paper tracker, or the demo runner.
