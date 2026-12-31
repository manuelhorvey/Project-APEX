#!/usr/bin/env bash
# Idempotent boot/restart recovery for the APEX box.
# Safe to run repeatedly. Never starts a second copy of a running service.
# Never prints the signing key or the MT5 investor password.
#
# Order:
#   1. MT5 terminal, demo login, read-only bridge 18812
#   2. Production shadow (/workspace/apex-live-run, state /workspace/apex-shadow)
#   3. Calendar refresh loop
#   4. Scalping paper tracker
#   5. Demo runner, only if it was previously enabled and is not already running
set -euo pipefail

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
LIVE_DIR="${APEX_LIVE_DIR:-/workspace/apex-live-run/research/live}"
SHADOW_DIR="${APEX_SHADOW_DIR:-/workspace/apex-shadow}"
CALENDAR_DIR="${APEX_CALENDAR_SERVICE:-/workspace/apex-calendar/service}"
PAPER_ROOT="${APEX_PAPER_TRACKER_ROOT:-/workspace/apex-wt-scalp-r3}"
DEMO_CONFIG="${APEX_DEMO_CONFIG:-/workspace/apex-demo-live/demo-436921728.yaml}"
KEY_FILE="${APEX_RISK_SIGNING_KEY_FILE:-/workspace/apex-demo-live/secrets/risk_signing_key}"
RUN_DIR="${APEX_DEMO_RUN_DIR:-/workspace/mt5/run}"
LOCK_FILE="${APEX_BOOT_RECOVER_LOCK:-/workspace/mt5/run/apex_boot_recover.lock}"

mkdir -p "$RUN_DIR"
exec 8>"$LOCK_FILE"
if ! flock -n 8; then
  echo "apex boot recovery already running"
  exit 0
fi

log() { echo "$(date -u +"%Y-%m-%dT%H:%M:%SZ") [apex-boot-recover] $*"; }

terminal_running() {
  pgrep -f 'terminal64.exe /portable' >/dev/null 2>&1
}

port_listening() {
  ss -tln 2>/dev/null | grep -q ":$1 "
}

log "1/5 MT5 terminal, login, and read-only bridge 18812"
if ! python3 "$REPO_ROOT/scripts/apex_wine_recover.py" ensure; then
  log "ERROR: Wine is unavailable; see docs/runbooks/restart-boot-recovery.md"
  exit 1
fi
if ! terminal_running; then
  log "terminal down; starting"
  /workspace/mt5/bridge/start_terminal.sh
else
  log "terminal already running"
fi
if ! port_listening 18812; then
  log "read-only bridge 18812 down; starting"
  /workspace/mt5/bridge/start_bridge.sh
else
  log "read-only bridge 18812 already listening"
fi
if [[ -x "$LIVE_DIR/scripts/mt5_supervisor.sh" ]]; then
  if [[ -f /workspace/mt5/run/mt5_supervisor.pid ]] && kill -0 "$(cat /workspace/mt5/run/mt5_supervisor.pid)" 2>/dev/null; then
    log "MT5 supervisor already running"
  else
    (cd "$LIVE_DIR" && ./scripts/mt5_supervisor.sh start) || log "WARN: mt5 supervisor start returned non-zero"
  fi
fi
"$REPO_ROOT/scripts/mt5_readonly_login.py" || {
  log "ERROR: demo login not verified"
  exit 1
}

log "2/5 production shadow"
if [[ -f "$SHADOW_DIR/supervisor.pid" ]] && kill -0 "$(cat "$SHADOW_DIR/supervisor.pid")" 2>/dev/null; then
  log "shadow supervisor already running (PID $(cat "$SHADOW_DIR/supervisor.pid"))"
else
  (cd "$LIVE_DIR" && ./scripts/supervisor.sh start)
fi

log "3/5 calendar refresh loop"
if pgrep -f 'calendar_refresh.sh _run' >/dev/null 2>&1; then
  log "calendar refresh already running"
else
  (cd "$CALENDAR_DIR" && bash research/live/scripts/calendar_refresh.sh start)
fi

log "4/5 scalping paper tracker"
if pgrep -f 'paper_tracker.py --loop' >/dev/null 2>&1; then
  log "paper tracker already running"
else
  (cd "$PAPER_ROOT" && bash research/scalping/scalp_paper_tracker.sh start)
fi

log "5/5 demo runner"
runner_pid_file="$RUN_DIR/demo_runner.pid"
if [[ -f "$runner_pid_file" ]] && kill -0 "$(cat "$runner_pid_file")" 2>/dev/null; then
  log "demo runner already running (PID $(cat "$runner_pid_file"))"
  exit 0
fi
if [[ ! -f "$DEMO_CONFIG" ]]; then
  log "demo config missing; not starting demo runner"
  exit 0
fi
if [[ ! -f "$KEY_FILE" ]]; then
  log "signing key file missing; not starting demo runner"
  exit 1
fi
if ! grep -q 'broker_mode: demo' "$DEMO_CONFIG"; then
  log "demo config is not broker_mode demo; not starting demo runner"
  exit 0
fi
export APEX_DEMO_RESTART_MT5=0
export APEX_RISK_SIGNING_KEY_FILE="$KEY_FILE"
"$REPO_ROOT/scripts/demo_runner_restart.sh" --config "$DEMO_CONFIG" --poll-interval 60
log "demo runner start requested"
