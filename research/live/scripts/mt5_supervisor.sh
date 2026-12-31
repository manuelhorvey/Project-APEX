#!/usr/bin/env bash
# Supervise the Wine MT5 terminal and the read-only bridge.
# Performs active read-probe health checks (detects hung bridges, not just listening ports)
# and supports a separate batch bridge port (default 18813) for history exports so batch
# jobs never contend with the production shadow bridge (default 18812).
# Runtime files stay under /workspace/mt5. This script never places orders.
# Usage: ./scripts/mt5_supervisor.sh {start|stop|status|ensure|start-batch|stop-batch|status-batch}
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
LIVE_DIR="$(cd "${SCRIPT_DIR}/.." && pwd)"
MT5_ROOT="${APEX_MT5_ROOT:-/workspace/mt5}"
BRIDGE_DIR="${MT5_ROOT}/bridge"
RUN_DIR="${MT5_ROOT}/run"
LOG_DIR="${MT5_ROOT}/logs"
PID_FILE="${RUN_DIR}/mt5_supervisor.pid"
LOG_FILE="${LOG_DIR}/mt5_supervisor.log"
INTERVAL="${APEX_MT5_SUPERVISOR_INTERVAL:-30}"
PORT="${APEX_MT5_BRIDGE_PORT:-18812}"
BATCH_PORT="${APEX_MT5_BATCH_BRIDGE_PORT:-18813}"
HEALTH_TIMEOUT="${APEX_MT5_HEALTH_TIMEOUT:-6}"
HEALTH_ATTEMPTS="${APEX_MT5_HEALTH_ATTEMPTS:-3}"
HEALTH_RETRY_DELAY="${APEX_MT5_HEALTH_RETRY_DELAY:-5}"

if [[ ! "$HEALTH_ATTEMPTS" =~ ^[1-9][0-9]*$ || ! "$HEALTH_RETRY_DELAY" =~ ^[0-9]+$ ]]; then
  echo "APEX_MT5_HEALTH_ATTEMPTS must be a positive integer and APEX_MT5_HEALTH_RETRY_DELAY a non-negative integer" >&2
  exit 2
fi

log_sup() {
  echo "$(date -u +"%Y-%m-%dT%H:%M:%SZ") [mt5-supervisor] $*" >> "${LOG_FILE}"
}

mkdir -p "${RUN_DIR}" "${LOG_DIR}"

port_listening() {
  local p="$1"
  ss -tln 2>/dev/null | grep -q ":${p} "
}

bridge_up() {
  port_listening "${PORT}"
}

run_health_probe() {
  local p="$1"
  (
    cd "${LIVE_DIR}"
    timeout "$((HEALTH_TIMEOUT + 4))" uv run --no-sync python -m apexlive.mt5_client \
      --health-check --port "${p}" --timeout "${HEALTH_TIMEOUT}" 2>&1
  )
}

bridge_read_ok() {
  local p="$1"
  if ! port_listening "${p}"; then
    return 1
  fi
  run_health_probe "${p}" >/dev/null 2>&1
}

kill_bridge_on_port() {
  local p="$1"
  pkill -f "apex_bridge_server\.py.*--port ${p}\b" 2>/dev/null || true
  if [[ "${p}" == "${PORT}" && -f "${RUN_DIR}/bridge.pid" ]]; then
    kill "$(cat "${RUN_DIR}/bridge.pid")" 2>/dev/null || true
    rm -f "${RUN_DIR}/bridge.pid"
  fi
  if [[ "${p}" == "${BATCH_PORT}" && -f "${RUN_DIR}/bridge_batch.pid" ]]; then
    kill "$(cat "${RUN_DIR}/bridge_batch.pid")" 2>/dev/null || true
    rm -f "${RUN_DIR}/bridge_batch.pid"
  fi
  sleep 2
}

terminal_up() {
  pgrep -f 'terminal64.exe /portable' >/dev/null 2>&1
}

start_main_bridge() {
  BRIDGE_PORT="${PORT}" "${BRIDGE_DIR}/start_bridge.sh" >> "${LOG_FILE}" 2>&1 || true
}

check_main_bridge() {
  local attempt=1 rc output detail
  while true; do
    if ! port_listening "${PORT}"; then
      log_sup "bridge down on port ${PORT}; starting"
      start_main_bridge
      return 0
    fi
    rc=0
    output="$(run_health_probe "${PORT}")" || rc=$?
    if [[ "$rc" == 0 ]]; then
      if (( attempt > 1 )); then
        log_sup "bridge on port ${PORT} recovered on probe ${attempt}/${HEALTH_ATTEMPTS}; bridge left running"
      fi
      return 0
    fi

    # The bridge answered. Restarting it cannot reconnect the terminal to the
    # broker and would interrupt every client sharing this bridge.
    # Recognize the message as well as exit code 3 for older health-check clients.
    if [[ "$rc" == 3 || "$output" == *"detail=terminal reports connected=False"* ]]; then
      log_sup "bridge on port ${PORT} is responding but terminal is disconnected from broker; bridge left running, waiting for terminal to reconnect or log in"
      return 0
    fi

    detail="$(printf '%s' "$output" | tr '\r\n' '  ' | cut -c1-500)"
    log_sup "bridge probe ${attempt}/${HEALTH_ATTEMPTS} failed on port ${PORT} (exit ${rc}): ${detail:-no output}"
    if (( attempt >= HEALTH_ATTEMPTS )); then
      break
    fi
    sleep "${HEALTH_RETRY_DELAY}"
    attempt=$((attempt + 1))
  done

  log_sup "bridge HUNG on port ${PORT} (read probe failed); killing and restarting"
  kill_bridge_on_port "${PORT}"
  start_main_bridge
}

ensure_once() {
  if ! terminal_up; then
    log_sup "terminal down; starting"
    "${BRIDGE_DIR}/start_terminal.sh" >> "${LOG_FILE}" 2>&1 || true
  fi
  check_main_bridge
}

start_batch_bridge() {
  if port_listening "${BATCH_PORT}" && bridge_read_ok "${BATCH_PORT}"; then
    echo "Batch bridge already healthy on 127.0.0.1:${BATCH_PORT}"
    return 0
  fi
  if port_listening "${BATCH_PORT}"; then
    kill_bridge_on_port "${BATCH_PORT}"
  fi
  # Start a dedicated bridge instance on BATCH_PORT for history exports
  (
    source "${BRIDGE_DIR}/common.sh"
    ensure_display
    if ! terminal_running; then "${BRIDGE_DIR}/start_terminal.sh"; sleep 10; fi
    cd "${BRIDGE_DIR}"
    nohup "${WINE}" "${WIN_PY}" 'Z:\workspace\mt5\bridge\win\apex_bridge_server.py'       --host 127.0.0.1 --port "${BATCH_PORT}" >> "${LOG_DIR}/bridge_batch.log" 2>&1 &
    echo $! > "${RUN_DIR}/bridge_batch.pid"
  )
  for _ in $(seq 1 30); do
    if port_listening "${BATCH_PORT}"; then
      echo "Batch bridge listening on 127.0.0.1:${BATCH_PORT}"
      return 0
    fi
    sleep 1
  done
  echo "Batch bridge failed to start on port ${BATCH_PORT}" >&2
  return 1
}

_loop() {
  trap 'exit 0' TERM INT
  while true; do
    ensure_once
    sleep "${INTERVAL}"
  done
}

case "${1:-status}" in
  ensure)
    ensure_once
    ;;
  start)
    if [[ -f "${PID_FILE}" ]] && kill -0 "$(cat "${PID_FILE}")" 2>/dev/null; then
      echo "MT5 supervisor already running (PID $(cat "${PID_FILE}"))"
      exit 0
    fi
    nohup bash "${BASH_SOURCE[0]}" _run </dev/null >> "${LOG_FILE}" 2>&1 &
    echo "$!" > "${PID_FILE}"
    echo "Started MT5 supervisor (PID $(cat "${PID_FILE}"), log: ${LOG_FILE})"
    ;;
  _run)
    _loop
    ;;
  stop)
    if [[ -f "${PID_FILE}" ]]; then
      kill "$(cat "${PID_FILE}")" 2>/dev/null || true
      rm -f "${PID_FILE}"
    fi
    echo "Stopped MT5 supervisor. Terminal and bridge were left running."
    ;;
  start-batch)
    start_batch_bridge
    ;;
  stop-batch)
    kill_bridge_on_port "${BATCH_PORT}"
    echo "Stopped batch bridge on port ${BATCH_PORT}."
    ;;
  status-batch)
    if bridge_read_ok "${BATCH_PORT}"; then
      echo "batch bridge: HEALTHY on 127.0.0.1:${BATCH_PORT}"
    elif port_listening "${BATCH_PORT}"; then
      echo "batch bridge: HUNG (listening but read probe failed) on 127.0.0.1:${BATCH_PORT}"
      exit 1
    else
      echo "batch bridge: stopped"
      exit 1
    fi
    ;;
  status)
    if [[ -f "${PID_FILE}" ]] && kill -0 "$(cat "${PID_FILE}")" 2>/dev/null; then
      echo "MT5 supervisor: RUNNING (PID $(cat "${PID_FILE}"))"
    else
      echo "MT5 supervisor: STOPPED"
    fi
    terminal_up && echo "terminal: running" || echo "terminal: stopped"
    if bridge_read_ok "${PORT}"; then
      echo "bridge: HEALTHY (read probe OK) on 127.0.0.1:${PORT}"
    elif port_listening "${PORT}"; then
      echo "bridge: HUNG (listening but read probe failed) on 127.0.0.1:${PORT}"
    else
      echo "bridge: stopped"
    fi
    ;;
  *)
    echo "Usage: $0 {start|stop|status|ensure|start-batch|stop-batch|status-batch}"
    exit 2
    ;;
esac
