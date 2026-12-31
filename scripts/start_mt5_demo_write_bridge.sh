#!/usr/bin/env bash
# Launch the isolated MT5 DEMO write bridge on 127.0.0.1:18813.
#
# SHIPPED DISABLED — DO NOT RUN until the owner explicitly approves the
# one-time demo micro-order verification runbook and switches MT5 to the
# demo trading password with AlgoTrading enabled.
#
# The read-only shadow data bridge on 127.0.0.1:18812 is NEVER touched by
# this script.
set -euo pipefail

if [ "${APEX_DEMO_ORDERS_ENABLED:-0}" != "1" ]; then
  echo "ERROR: APEX_DEMO_ORDERS_ENABLED must be set to 1 before starting the demo write bridge." >&2
  exit 1
fi

if [ -z "${APEX_MT5_DEMO_ALLOWLIST_LOGINS:-}" ]; then
  echo "ERROR: APEX_MT5_DEMO_ALLOWLIST_LOGINS must be set (e.g. 436921728)." >&2
  exit 1
fi

if [ -z "${APEX_RISK_SIGNING_KEY:-}" ]; then
  echo "ERROR: APEX_RISK_SIGNING_KEY must be set (shared HMAC-SHA256 key)." >&2
  exit 1
fi

WRITE_BRIDGE_PORT="${APEX_MT5_WRITE_BRIDGE_PORT:-18813}"
if [ "$WRITE_BRIDGE_PORT" = "18812" ]; then
  echo "ERROR: Refusing to bind write bridge to read-only bridge port 18812." >&2
  exit 1
fi

REPO_ROOT="$(cd "$(dirname "$0")/.." && pwd)"
MT5_ROOT="/workspace/mt5"
RUN_DIR="$MT5_ROOT/run"
LOG_DIR="$MT5_ROOT/logs"
WINE="/opt/wine-devel/bin/wine"
WIN_PY='C:\Python311\python.exe'
PID_FILE="$RUN_DIR/demo_write_bridge.pid"
LOG_FILE="$LOG_DIR/demo_write_bridge.log"

export WINEPREFIX="$MT5_ROOT/wineprefix"
export WINEDEBUG=-all
export WINEDLLOVERRIDES="mscoree,mshtml="
# Wine embedded Python ignores PYTHONPATH (python311._pth). The launcher
# adds the repository src directory to sys.path itself.
LAUNCHER="Z:${REPO_ROOT}/scripts/mt5_demo_write_bridge_launcher.py"

mkdir -p "$RUN_DIR" "$LOG_DIR"

if ss -tln 2>/dev/null | grep -q ":${WRITE_BRIDGE_PORT} "; then
  echo "MT5 demo write bridge already listening on 127.0.0.1:${WRITE_BRIDGE_PORT}"
  exit 0
fi

nohup "$WINE" "$WIN_PY" "$LAUNCHER" \
  --host 127.0.0.1 \
  --port "$WRITE_BRIDGE_PORT" \
  >>"$LOG_FILE" 2>&1 &
echo $! > "$PID_FILE"

for _ in $(seq 1 30); do
  if ss -tln 2>/dev/null | grep -q ":${WRITE_BRIDGE_PORT} "; then
    echo "MT5 demo write bridge listening on 127.0.0.1:${WRITE_BRIDGE_PORT} (pid=$(cat "$PID_FILE"))"
    exit 0
  fi
  sleep 1
done

echo "ERROR: MT5 demo write bridge failed to start; inspect $LOG_FILE" >&2
exit 1
