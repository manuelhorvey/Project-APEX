#!/usr/bin/env bash
# Standalone economic-calendar refresh loop for hosts without cron (Linux).
# Usage: calendar_refresh.sh {start|stop|status|once|_run}
#
# The loop checks every 30 minutes. The CLI downloads only when its cache is at
# least four hours old and never more than once per hour. This service does not
# start, stop or modify the shadow or MT5 supervisors.
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_DIR="$(cd "${SCRIPT_DIR}/../../.." && pwd)"
SNAPSHOT="${APEX_CALENDAR__SNAPSHOT_PATH:-/workspace/apex-calendar/snapshot.json}"
CAL_DIR="$(dirname "${SNAPSHOT}")"
PID_FILE="${CAL_DIR}/calendar-refresh.pid"
LOG_FILE="${CAL_DIR}/calendar-refresh.log"
LOOP_LOCK="${CAL_DIR}/calendar-refresh.lock"
POLL_SECONDS="${APEX_CALENDAR_POLL_SECONDS:-1800}"

if [[ -n "${APEX_PYTHON:-}" ]]; then
  PYTHON="${APEX_PYTHON}"
elif [[ -x "${REPO_DIR}/.venv/bin/python" ]]; then
  PYTHON="${REPO_DIR}/.venv/bin/python"
else
  PYTHON="$(command -v python3)"
fi
export PYTHONPATH="${REPO_DIR}/src${PYTHONPATH:+:${PYTHONPATH}}"

if [[ ! "${POLL_SECONDS}" =~ ^[0-9]+$ ]] || (( POLL_SECONDS < 60 )); then
  echo "APEX_CALENDAR_POLL_SECONDS must be an integer of at least 60" >&2
  exit 2
fi

mkdir -p "${CAL_DIR}"

_refresh() {
  echo "$(date -u +"%Y-%m-%dT%H:%M:%SZ") [calendar] checking ${SNAPSHOT}"
  "${PYTHON}" -m apex.cli calendar refresh --output "${SNAPSHOT}"
}

_running() {
  [[ -f "${PID_FILE}" ]] || return 1
  local pid
  pid="$(cat "${PID_FILE}")"
  [[ "${pid}" =~ ^[0-9]+$ ]] || return 1
  [[ -r "/proc/${pid}/cmdline" ]] || return 1
  tr '\0' ' ' < "/proc/${pid}/cmdline" | grep -q "calendar_refresh.sh _run"
}

case "${1:-status}" in
  once)
    _refresh
    ;;
  _run)
    exec 9>"${LOOP_LOCK}"
    if ! flock -n 9; then
      echo "Calendar refresh loop already running" >&2
      exit 1
    fi
    echo "$$" > "${PID_FILE}"
    sleep_pid=""
    cleanup() {
      if [[ -n "${sleep_pid}" ]]; then
        kill "${sleep_pid}" 2>/dev/null || true
      fi
      rm -f "${PID_FILE}"
      exit 0
    }
    trap cleanup TERM INT
    while true; do
      _refresh 9>&- || echo "$(date -u +"%Y-%m-%dT%H:%M:%SZ") [calendar] WARN refresh failed; existing snapshot will age out"
      sleep "${POLL_SECONDS}" &
      sleep_pid=$!
      wait "${sleep_pid}" || true
      sleep_pid=""
    done
    ;;
  start)
    if _running; then
      echo "Calendar refresh: already running (PID $(cat "${PID_FILE}"))"
      exit 0
    fi
    nohup bash "${BASH_SOURCE[0]}" _run </dev/null >> "${LOG_FILE}" 2>&1 &
    for _ in 1 2 3 4 5 6 7 8 9 10; do
      if _running; then
        echo "Calendar refresh: started (PID $(cat "${PID_FILE}"), logs: ${LOG_FILE})"
        exit 0
      fi
      sleep 0.2
    done
    echo "Calendar refresh did not start; see ${LOG_FILE}" >&2
    exit 1
    ;;
  stop)
    if _running; then
      pid="$(cat "${PID_FILE}")"
      kill "${pid}"
      for _ in 1 2 3 4 5 6 7 8 9 10; do
        _running || break
        sleep 0.2
      done
      echo "Calendar refresh: stopped"
    else
      echo "Calendar refresh: not running"
    fi
    ;;
  status)
    rc=0
    if _running; then
      echo "Calendar refresh: RUNNING (PID $(cat "${PID_FILE}"))"
    else
      echo "Calendar refresh: STOPPED"
      rc=1
    fi
    "${PYTHON}" -m apex.cli calendar status --snapshot "${SNAPSHOT}" || rc=1
    exit "${rc}"
    ;;
  *)
    echo "Usage: $0 {start|stop|status|once}" >&2
    exit 2
    ;;
esac
