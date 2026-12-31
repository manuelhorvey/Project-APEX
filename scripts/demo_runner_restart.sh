#!/usr/bin/env bash
# Restart the APEX demo runner after a box reboot or clean stop.
# Loads the signing key from the mode-600 key file. Never prints the key.
#
# Usage:
#   ./scripts/demo_runner_restart.sh [--config <path.yaml>] [--poll-interval 60]
set -euo pipefail

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
CONFIG_PATH="${APEX_DEMO_CONFIG:-/workspace/apex-demo-live/demo-436921728.yaml}"
POLL_INTERVAL="${APEX_DEMO_POLL_INTERVAL:-60}"
KEY_FILE="${APEX_RISK_SIGNING_KEY_FILE:-/workspace/apex-demo-live/secrets/risk_signing_key}"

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
    *)
      echo "ERROR: unknown argument: $1" >&2
      exit 2
      ;;
  esac
done

if [[ ! -f "$KEY_FILE" ]]; then
  echo "ERROR: signing key file not found: $KEY_FILE" >&2
  exit 1
fi
mode="$(stat -c '%a' "$KEY_FILE")"
if [[ "$mode" != "600" ]]; then
  echo "ERROR: signing key file must be mode 600 (got $mode)." >&2
  exit 1
fi

export APEX_RISK_SIGNING_KEY_FILE="$KEY_FILE"
export APEX_DEMO_ORDERS_ENABLED=1
export APEX_MT5_DEMO_ALLOWLIST_LOGINS="${APEX_MT5_DEMO_ALLOWLIST_LOGINS:-436921728}"

exec "$REPO_ROOT/scripts/demo_runner_supervisor.sh" start \
  --config "$CONFIG_PATH" \
  --poll-interval "$POLL_INTERVAL"
