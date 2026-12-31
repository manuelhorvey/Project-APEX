#!/usr/bin/env bash
# Supervisor for the APEX MT5 DEMO trading runner (no cron/systemd required).
#
# Manages:
#   1. MT5 terminal AlgoTrading enablement via common.ini (backed up + SHA-256 verified)
#   2. Isolated MT5 DEMO write bridge on 127.0.0.1:18813 (via start_mt5_demo_write_bridge.sh)
#   3. Always-on 'apex run-demo' loop with PID file, heartbeat, status.json, and alerts.jsonl
#
# Coexistence invariants:
#   - NEVER touches the read-only shadow bridge on 127.0.0.1:18812 or /workspace/apex-live-run.
#   - Keeps any MT5 terminal restart brief and verifies 18812 health afterwards.
#   - Clean stop restores common.ini (AlgoTrading OFF) and stops 18813.
#
# SHIPPED DISABLED — DO NOT RUN 'start' until the owner explicitly approves
# demo trading enablement per docs/runbooks/demo-trading-enablement.md.
#
# Usage:
#   ./scripts/demo_runner_supervisor.sh {start|stop|status|kill-switch} --config <path.yaml>
set -euo pipefail

ACTION="${1:-status}"
shift || true

CONFIG_PATH=""
POLL_INTERVAL="${APEX_DEMO_POLL_INTERVAL:-60}"
RESTART_MT5="${APEX_DEMO_RESTART_MT5:-1}"
WRITE_BRIDGE_PORT="${APEX_MT5_WRITE_BRIDGE_PORT:-18813}"
READONLY_BRIDGE_PORT="${APEX_MT5_READONLY_BRIDGE_PORT:-18812}"

while [[ $# -gt 0 ]]; do
  case "$1" in
    --config)
      CONFIG_PATH="$2"
      shift 2
      ;;
    --poll-interval)
      POLL_INTERVAL="$2"
      shift 2
      ;;
    --no-mt5-restart)
      RESTART_MT5="0"
      shift
      ;;
    *)
      echo "ERROR: unknown argument: $1" >&2
      exit 2
      ;;
  esac
done

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
MT5_ROOT="${APEX_MT5_ROOT:-/workspace/mt5}"
RUN_DIR="${APEX_DEMO_RUN_DIR:-$MT5_ROOT/run}"
LOG_DIR="${APEX_DEMO_LOG_DIR:-$MT5_ROOT/logs}"
RUNNER_PID_FILE="$RUN_DIR/demo_runner.pid"
BRIDGE_PID_FILE="$RUN_DIR/demo_write_bridge.pid"
RUNNER_LOG="$LOG_DIR/demo_runner.log"
ALGO_CTL="$REPO_ROOT/scripts/mt5_algotrading_ctl.py"
BRIDGE_LAUNCHER="$REPO_ROOT/scripts/start_mt5_demo_write_bridge.sh"

if [[ "$WRITE_BRIDGE_PORT" == "18812" ]]; then
  echo "ERROR: Refusing to use read-only bridge port 18812 for write bridge." >&2
  exit 1
fi

port_listening() {
  ss -tln 2>/dev/null | grep -q ":$1 "
}


KEY_FILE="${APEX_RISK_SIGNING_KEY_FILE:-/workspace/apex-demo-live/secrets/risk_signing_key}"

load_signing_key() {
  if [[ -n "${APEX_RISK_SIGNING_KEY:-}" ]]; then
    return 0
  fi
  if [[ ! -f "$KEY_FILE" ]]; then
    echo "ERROR: signing key file not found: $KEY_FILE" >&2
    exit 1
  fi
  local mode
  mode="$(stat -c '%a' "$KEY_FILE")"
  if [[ "$mode" != "600" ]]; then
    echo "ERROR: signing key file must be mode 600 (got $mode)." >&2
    exit 1
  fi
  APEX_RISK_SIGNING_KEY="$(tr -d '\n' < "$KEY_FILE")"
  export APEX_RISK_SIGNING_KEY
  if [[ -z "$APEX_RISK_SIGNING_KEY" ]]; then
    echo "ERROR: signing key file is empty." >&2
    exit 1
  fi
}

require_start_guards() {
  if [[ "${APEX_DEMO_ORDERS_ENABLED:-0}" != "1" ]]; then
    echo "ERROR: APEX_DEMO_ORDERS_ENABLED must be 1 to start demo runner." >&2
    exit 1
  fi
  if [[ -z "${APEX_MT5_DEMO_ALLOWLIST_LOGINS:-}" ]]; then
    echo "ERROR: APEX_MT5_DEMO_ALLOWLIST_LOGINS must be set (e.g. 436921728)." >&2
    exit 1
  fi
  load_signing_key
  if [[ -z "${APEX_RISK_SIGNING_KEY:-}" ]]; then
    echo "ERROR: APEX_RISK_SIGNING_KEY must be set." >&2
    exit 1
  fi
  if [[ -z "$CONFIG_PATH" || ! -f "$CONFIG_PATH" ]]; then
    echo "ERROR: --config <path.yaml> is required and must exist." >&2
    exit 1
  fi
}

cmd_start() {
  require_start_guards
  mkdir -p "$RUN_DIR" "$LOG_DIR"
  if [[ -f "$RUNNER_PID_FILE" ]] && kill -0 "$(cat "$RUNNER_PID_FILE")" 2>/dev/null; then
    echo "Demo runner already running (pid=$(cat "$RUNNER_PID_FILE"))"
    exit 0
  fi

  echo "[demo-supervisor] Checking demo configuration and RPyC dependency..."
  (
    cd "$REPO_ROOT"
    uv run --frozen --extra mt5 python -c '
import sys
from pathlib import Path
from apex.runtime.config import load_runtime_config
cfg = load_runtime_config(Path(sys.argv[1]))
if (cfg.broker_mode != "demo" or cfg.environment.value != "demo"
    or not cfg.execution_safety.live_broker_enabled
    or not cfg.execution_safety.owner_authorization_ref
    or not cfg.demo_execution.allowed_logins):
    raise SystemExit("ERROR: demo configuration is disabled or missing owner authorization/allow-list.")
print("Demo configuration preflight OK")
' "$CONFIG_PATH"
  )

  echo "[demo-supervisor] Enabling MT5 AlgoTrading via common.ini..."
  if [[ "$RESTART_MT5" == "1" ]]; then
    python3 "$ALGO_CTL" enable --restart-and-relogin --mt5-root "$MT5_ROOT" --readonly-port "$READONLY_BRIDGE_PORT"
  else
    python3 "$ALGO_CTL" enable --mt5-root "$MT5_ROOT" --readonly-port "$READONLY_BRIDGE_PORT"
  fi

  echo "[demo-supervisor] Starting isolated write bridge on 127.0.0.1:$WRITE_BRIDGE_PORT..."
  "$BRIDGE_LAUNCHER"

  echo "[demo-supervisor] Starting apex run-demo supervisor loop..."
  (
    cd "$REPO_ROOT"
    trap 'exit 0' TERM INT
    while true; do
      uv run --frozen --extra mt5 apex run-demo --config "$CONFIG_PATH" --once --json || true
      sleep "$POLL_INTERVAL"
    done
  ) >>"$RUNNER_LOG" 2>&1 &
  echo $! > "$RUNNER_PID_FILE"
  echo "[demo-supervisor] Started demo runner (pid=$(cat "$RUNNER_PID_FILE")), log=$RUNNER_LOG"
}

cmd_stop() {
  echo "[demo-supervisor] Stopping demo runner..."
  if [[ -f "$RUNNER_PID_FILE" ]]; then
    PID="$(cat "$RUNNER_PID_FILE")"
    if kill -0 "$PID" 2>/dev/null; then
      kill -TERM "$PID" 2>/dev/null || true
      for _ in $(seq 1 15); do
        if ! kill -0 "$PID" 2>/dev/null; then break; fi
        sleep 1
      done
      kill -KILL "$PID" 2>/dev/null || true
    fi
    rm -f "$RUNNER_PID_FILE"
  fi

  echo "[demo-supervisor] Stopping write bridge on port $WRITE_BRIDGE_PORT (18812 untouched)..."
  if [[ -f "$BRIDGE_PID_FILE" ]]; then
    BPID="$(cat "$BRIDGE_PID_FILE")"
    kill -TERM "$BPID" 2>/dev/null || true
    rm -f "$BRIDGE_PID_FILE"
  fi
  pkill -f "mt5_demo_write_bridge_launcher\.py.*--port $WRITE_BRIDGE_PORT" 2>/dev/null || true

  echo "[demo-supervisor] Restoring common.ini (AlgoTrading OFF)..."
  if [[ -f "$MT5_ROOT/run/algotrading_backup/common.ini.orig" ]]; then
    if [[ "$RESTART_MT5" == "1" ]]; then
      python3 "$ALGO_CTL" restore --restart-and-relogin --mt5-root "$MT5_ROOT" --readonly-port "$READONLY_BRIDGE_PORT"
    else
      python3 "$ALGO_CTL" restore --mt5-root "$MT5_ROOT" --readonly-port "$READONLY_BRIDGE_PORT"
    fi
  else
    echo "[demo-supervisor] No common.ini backup present; leaving common.ini untouched."
  fi
  echo "[demo-supervisor] Clean stop complete."
}

cmd_status() {
  local runner_up="false"
  local runner_pid=""
  if [[ -f "$RUNNER_PID_FILE" ]] && kill -0 "$(cat "$RUNNER_PID_FILE")" 2>/dev/null; then
    runner_up="true"
    runner_pid="$(cat "$RUNNER_PID_FILE")"
  fi
  local wb_up="false"
  port_listening "$WRITE_BRIDGE_PORT" && wb_up="true"
  local rb_up="false"
  port_listening "$READONLY_BRIDGE_PORT" && rb_up="true"
  echo "runner_up=$runner_up runner_pid=$runner_pid write_bridge_${WRITE_BRIDGE_PORT}=$wb_up readonly_bridge_${READONLY_BRIDGE_PORT}=$rb_up"
  python3 "$ALGO_CTL" status --mt5-root "$MT5_ROOT" --readonly-port "$READONLY_BRIDGE_PORT"
}

cmd_kill_switch() {
  require_start_guards
  echo "[demo-supervisor] Engaging kill switch + reduce-only flatten..."
  (
    cd "$REPO_ROOT"
    uv run --frozen --extra mt5 python -c '
import sys
from pathlib import Path
from apex.runtime import ApexPipeline, load_runtime_config
cfg = load_runtime_config(Path(sys.argv[1]))
pipe = ApexPipeline(cfg)
pipe.kill_switch.halt_all("operator supervisor kill-switch")
closed = pipe.flatten_open_positions(reason="operator_supervisor_kill_switch")
print(f"kill_switch_halted=True positions_flattened={closed}")
' "$CONFIG_PATH"
  )
}

case "$ACTION" in
  start) cmd_start ;;
  stop) cmd_stop ;;
  status) cmd_status ;;
  kill-switch) cmd_kill_switch ;;
  *)
    echo "Usage: $0 {start|stop|status|kill-switch} [--config <path.yaml>]" >&2
    exit 2
    ;;
esac
