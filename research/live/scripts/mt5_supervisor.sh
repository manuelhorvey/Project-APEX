#!/usr/bin/env bash
# Supervise the Wine MT5 terminal and the read-only bridge.
# Runtime files stay under /workspace/mt5. This script never places orders.
# Usage: ./scripts/mt5_supervisor.sh {start|stop|status|ensure}
set -euo pipefail

MT5_ROOT="${APEX_MT5_ROOT:-/workspace/mt5}"
BRIDGE_DIR="${MT5_ROOT}/bridge"
RUN_DIR="${MT5_ROOT}/run"
LOG_DIR="${MT5_ROOT}/logs"
PID_FILE="${RUN_DIR}/mt5_supervisor.pid"
LOG_FILE="${LOG_DIR}/mt5_supervisor.log"
INTERVAL="${APEX_MT5_SUPERVISOR_INTERVAL:-30}"
PORT="${APEX_MT5_BRIDGE_PORT:-18812}"

mkdir -p "${RUN_DIR}" "${LOG_DIR}"

bridge_up() {
  ss -tln 2>/dev/null | grep -q ":${PORT} "
}

terminal_up() {
  pgrep -f 'terminal64.exe /portable' >/dev/null 2>&1
}

ensure_once() {
  if ! terminal_up; then
    echo "$(date -u +"%Y-%m-%dT%H:%M:%SZ") [mt5-supervisor] terminal down; starting" >> "${LOG_FILE}"
    "${BRIDGE_DIR}/start_terminal.sh" >> "${LOG_FILE}" 2>&1 || true
  fi
  if ! bridge_up; then
    echo "$(date -u +"%Y-%m-%dT%H:%M:%SZ") [mt5-supervisor] bridge down; starting" >> "${LOG_FILE}"
    "${BRIDGE_DIR}/start_bridge.sh" >> "${LOG_FILE}" 2>&1 || true
  fi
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
  status)
    if [[ -f "${PID_FILE}" ]] && kill -0 "$(cat "${PID_FILE}")" 2>/dev/null; then
      echo "MT5 supervisor: RUNNING (PID $(cat "${PID_FILE}"))"
    else
      echo "MT5 supervisor: STOPPED"
    fi
    terminal_up && echo "terminal: running" || echo "terminal: stopped"
    bridge_up && echo "bridge: listening on 127.0.0.1:${PORT}" || echo "bridge: stopped"
    ;;
  *)
    echo "Usage: $0 {start|stop|status|ensure}"
    exit 2
    ;;
esac
