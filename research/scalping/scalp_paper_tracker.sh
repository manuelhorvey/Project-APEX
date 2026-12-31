#!/usr/bin/env bash
# Durable background service for APEX read-only scalping paper tracker.
# Usage: scalp_paper_tracker.sh {start|stop|restart|status|once|_run}
#
# Connects strictly to the read-only MT5 bridge on 127.0.0.1:18812.
# Never places orders, never touches port 18813, never restarts MT5 or shadow.
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
LEDGER_DIR="${APEX_SCALP_PAPER_DIR:-/workspace/apex-scalp-paper}"
PID_FILE="${LEDGER_DIR}/scalp-paper-tracker.pid"
LOG_FILE="${LEDGER_DIR}/scalp-paper-tracker.log"
LOCK_FILE="${LEDGER_DIR}/scalp-paper-tracker.lock"
POLL_SECONDS="${APEX_SCALP_PAPER_POLL_SECONDS:-60}"

if [[ -n "${APEX_PAPER_PYTHON:-}" ]]; then
  PYTHON="${APEX_PAPER_PYTHON}"
elif [[ -x "/workspace/apex-live-run/research/live/.venv/bin/python" ]]; then
  PYTHON="/workspace/apex-live-run/research/live/.venv/bin/python"
else
  PYTHON="$(command -v python3)"
fi

mkdir -p "${LEDGER_DIR}"

_running() {
  [[ -f "${PID_FILE}" ]] || return 1
  local pid
  pid="$(cat "${PID_FILE}")"
  [[ "${pid}" =~ ^[0-9]+$ ]] || return 1
  [[ -r "/proc/${pid}/cmdline" ]] || return 1
  tr '\0' ' ' < "/proc/${pid}/cmdline" | grep -q "paper_tracker.py --loop"
}

case "${1:-status}" in
  once)
    "${PYTHON}" "${SCRIPT_DIR}/paper_tracker.py" --once --ledger-dir "${LEDGER_DIR}"
    ;;
  _run)
    exec 9>"${LOCK_FILE}"
    if ! flock -n 9; then
      echo "Scalp paper tracker already running" >&2
      exit 1
    fi
    exec "${PYTHON}" "${SCRIPT_DIR}/paper_tracker.py" --loop --ledger-dir "${LEDGER_DIR}" --poll-seconds "${POLL_SECONDS}"
    ;;
  start)
    if _running; then
      echo "Scalp paper tracker: already running (PID $(cat "${PID_FILE}"))"
      exit 0
    fi
    nohup bash "${BASH_SOURCE[0]}" _run </dev/null >> "${LOG_FILE}" 2>&1 &
    echo "$!" > "${PID_FILE}"
    sleep 0.5
    if _running; then
      echo "Scalp paper tracker: started (PID $(cat "${PID_FILE}"), ledger: ${LEDGER_DIR}, log: ${LOG_FILE})"
      exit 0
    fi
    echo "Scalp paper tracker did not start; see ${LOG_FILE}" >&2
    exit 1
    ;;
  stop)
    if _running; then
      kill "$(cat "${PID_FILE}")"
      sleep 0.5
      rm -f "${PID_FILE}"
      echo "Scalp paper tracker: stopped"
    else
      echo "Scalp paper tracker: not running"
    fi
    ;;
  restart)
    bash "${BASH_SOURCE[0]}" stop || true
    bash "${BASH_SOURCE[0]}" start
    ;;
  status)
    if _running; then
      echo "Scalp paper tracker daemon: RUNNING (PID $(cat "${PID_FILE}"))"
    else
      echo "Scalp paper tracker daemon: STOPPED"
    fi
    "${PYTHON}" "${SCRIPT_DIR}/paper_tracker.py" --status --ledger-dir "${LEDGER_DIR}"
    ;;
  *)
    echo "Usage: $0 {start|stop|restart|status|once}" >&2
    exit 2
    ;;
esac
