#!/usr/bin/env bash
# Auto-restarting supervisor for Project APEX Engine 02 live shadow service.
# Usage: ./scripts/supervisor.sh {start|stop|status}
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
LIVE_DIR="$(cd "${SCRIPT_DIR}/.." && pwd)"
SHADOW_DIR="${APEX_SHADOW_DIR:-/workspace/apex-shadow}"
PID_FILE="${SHADOW_DIR}/supervisor.pid"
CHILD_PID_FILE="${SHADOW_DIR}/shadow.pid"
LOG_FILE="${SHADOW_DIR}/shadow.log"
POLL_SECONDS="${APEX_POLL_SECONDS:-60}"

mkdir -p "${SHADOW_DIR}"

_loop() {
  trap 'if [[ -f "${CHILD_PID_FILE}" ]]; then kill "$(cat "${CHILD_PID_FILE}")" 2>/dev/null || true; fi; exit 0' TERM INT
  while true; do
    echo "$(date -u +"%Y-%m-%dT%H:%M:%SZ") [supervisor] running off-box ledger backup/anchor..." >> "${LOG_FILE}"
    "${SCRIPT_DIR}/backup_ledgers.sh" backup >> "${LOG_FILE}" 2>&1 || true
    echo "$(date -u +"%Y-%m-%dT%H:%M:%SZ") [supervisor] starting apexlive shadow service..." >> "${LOG_FILE}"
    (
      cd "${LIVE_DIR}"
      exec uv run --no-sync python scripts/run_shadow.py \
        --output-dir "${SHADOW_DIR}" \
        --poll-seconds "${POLL_SECONDS}" \
        ${APEX_SHADOW_EXTRA_ARGS:---candidates}
    ) >> "${LOG_FILE}" 2>&1 &
    CHILD_PID=$!
    echo "${CHILD_PID}" > "${CHILD_PID_FILE}"
    wait "${CHILD_PID}" || true
    EXIT_CODE=$?
    echo "$(date -u +"%Y-%m-%dT%H:%M:%SZ") [supervisor] shadow process exited (code=${EXIT_CODE}); restarting in 10s..." >> "${LOG_FILE}"
    sleep 10
  done
}

case "${1:-status}" in
  start)
    if [[ -f "${PID_FILE}" ]] && kill -0 "$(cat "${PID_FILE}")" 2>/dev/null; then
      echo "Supervisor already running (PID $(cat "${PID_FILE}"))"
      exit 0
    fi
    nohup bash "${BASH_SOURCE[0]}" _run </dev/null >> "${LOG_FILE}" 2>&1 &
    SUP_PID=$!
    echo "${SUP_PID}" > "${PID_FILE}"
    echo "Started APEX Engine 02 shadow supervisor (PID ${SUP_PID}, logs: ${LOG_FILE})"
    ;;
  _run)
    _loop
    ;;
  stop)
    if [[ -f "${PID_FILE}" ]]; then
      SUP_PID="$(cat "${PID_FILE}")"
      kill "${SUP_PID}" 2>/dev/null || true
      rm -f "${PID_FILE}"
    fi
    if [[ -f "${CHILD_PID_FILE}" ]]; then
      kill "$(cat "${CHILD_PID_FILE}")" 2>/dev/null || true
      rm -f "${CHILD_PID_FILE}"
    fi
    echo "Stopped APEX Engine 02 shadow service."
    ;;
  status)
    if [[ -f "${PID_FILE}" ]] && kill -0 "$(cat "${PID_FILE}")" 2>/dev/null; then
      echo "Supervisor: RUNNING (PID $(cat "${PID_FILE}"))"
      if [[ -f "${CHILD_PID_FILE}" ]] && kill -0 "$(cat "${CHILD_PID_FILE}")" 2>/dev/null; then
        echo "Shadow worker: RUNNING (PID $(cat "${CHILD_PID_FILE}"))"
      else
        echo "Shadow worker: RESTARTING"
      fi
      if [[ -f "${SHADOW_DIR}/heartbeat.json" ]]; then
        cat "${SHADOW_DIR}/heartbeat.json"
      fi
    else
      echo "Supervisor: STOPPED"
      exit 1
    fi
    ;;
  *)
    echo "Usage: $0 {start|stop|status}"
    exit 2
    ;;
esac
