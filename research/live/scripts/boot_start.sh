#!/usr/bin/env bash
# Boot recovery script for Project APEX Engine 02 live shadow stack (paper only).
# Starts the MT5 terminal + read-only bridge supervisor, then the shadow supervisor,
# and triggers an off-box ledger backup/anchor.
#
# On hosts with cron available, install as:
#   @reboot /workspace/apex-live-run/research/live/scripts/boot_start.sh >> /workspace/apex-shadow/boot.log 2>&1
# On containers without cron or systemd user sessions, invoke this script on container startup.
set -euo pipefail

LIVE_DIR="${APEX_LIVE_DIR:-/workspace/apex-live-run/research/live}"
SHADOW_DIR="${APEX_SHADOW_DIR:-/workspace/apex-shadow}"
mkdir -p "${SHADOW_DIR}"

echo "$(date -u +"%Y-%m-%dT%H:%M:%SZ") [boot_start] starting APEX live shadow stack from ${LIVE_DIR}"

cd "${LIVE_DIR}"
./scripts/mt5_supervisor.sh start
# Give MT5 terminal/bridge a moment to come up before shadow starts
sleep 5
./scripts/supervisor.sh start

# Best-effort off-box ledger backup & anchor on boot
./scripts/backup_ledgers.sh backup || echo "$(date -u +"%Y-%m-%dT%H:%M:%SZ") [boot_start] WARN: backup_ledgers failed (will retry on next cycle)"

echo "$(date -u +"%Y-%m-%dT%H:%M:%SZ") [boot_start] startup complete"
