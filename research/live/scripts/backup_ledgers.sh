#!/usr/bin/env bash
# Off-box backup and hash-chain anchoring of Project APEX shadow ledgers to a GitHub SECRET gist.
#
# Security note: A GitHub secret gist is UNLISTED (not private); anyone with the URL can view it.
# Shadow ledgers contain only paper-trading decisions and zero secrets, passwords, or API keys.
# Each update creates an immutable revision in GitHub's gist revision history (append-only anchor).
#
# Usage:
#   ./scripts/backup_ledgers.sh [backup|verify]
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
LIVE_DIR="$(cd "${SCRIPT_DIR}/.." && pwd)"
SHADOW_DIR="${APEX_SHADOW_DIR:-/workspace/apex-shadow}"
GIST_ID_FILE="${APEX_ANCHOR_GIST_ID_FILE:-${SHADOW_DIR}/anchor_gist_id.txt}"
CMD="${1:-backup}"

if ! command -v gh >/dev/null 2>&1; then
  echo "ERROR: gh CLI is required for off-box gist backup/anchoring" >&2
  exit 1
fi

get_gist_id() {
  if [[ -n "${APEX_ANCHOR_GIST_ID:-}" ]]; then
    echo "${APEX_ANCHOR_GIST_ID}"
  elif [[ -f "${GIST_ID_FILE}" ]]; then
    tr -d '[:space:]' < "${GIST_ID_FILE}"
  else
    echo ""
  fi
}

case "${CMD}" in
  verify)
    GIST_ID="$(get_gist_id)"
    if [[ -z "${GIST_ID}" ]]; then
      echo "ERROR: No anchor gist ID found at ${GIST_ID_FILE} (run backup first)" >&2
      exit 1
    fi
    cd "${LIVE_DIR}"
    exec uv run --no-sync python -m apexlive.anchor verify --shadow-dir "${SHADOW_DIR}" --gist-id "${GIST_ID}"
    ;;
  backup)
    TMP_DIR="$(mktemp -d)"
    trap 'rm -rf "${TMP_DIR}"' EXIT
    MANIFEST_PATH="${TMP_DIR}/heads_manifest.json"
    (
      cd "${LIVE_DIR}"
      uv run --no-sync python -m apexlive.anchor manifest --shadow-dir "${SHADOW_DIR}" --out "${MANIFEST_PATH}"
    )

    GIST_ID="$(get_gist_id)"
    if [[ -z "${GIST_ID}" ]]; then
      FILES=("${MANIFEST_PATH}")
      for f in "${SHADOW_DIR}/ledgers/"*.jsonl; do
        [[ -f "${f}" ]] && FILES+=("${f}")
      done
      # gh gist create creates a SECRET (unlisted) gist by default (no --public flag)
      GIST_URL="$(gh gist create --desc "Project APEX live shadow ledgers & anchor heads (paper only, no secrets)" "${FILES[@]}")"
      GIST_ID="${GIST_URL##*/}"
      echo "${GIST_ID}" > "${GIST_ID_FILE}"
      chmod 600 "${GIST_ID_FILE}"
      echo "Created secret anchor gist: ${GIST_URL} (id saved to ${GIST_ID_FILE})"
    else
      PAYLOAD_PATH="${TMP_DIR}/patch_payload.json"
      python3 - "${MANIFEST_PATH}" "${SHADOW_DIR}/ledgers" "${PAYLOAD_PATH}" <<'PY'
import json, pathlib, sys
manifest_path = pathlib.Path(sys.argv[1])
ledgers_dir = pathlib.Path(sys.argv[2])
out_path = pathlib.Path(sys.argv[3])
files = {
    "heads_manifest.json": {"content": manifest_path.read_text(encoding="utf-8")}
}
for lp in sorted(ledgers_dir.glob("*.jsonl")):
    files[lp.name] = {"content": lp.read_text(encoding="utf-8")}
payload = {
    "description": "Project APEX live shadow ledgers & anchor heads (paper only, no secrets)",
    "files": files,
}
out_path.write_text(json.dumps(payload), encoding="utf-8")
PY
      GIST_URL="$(gh api -X PATCH "/gists/${GIST_ID}" --input "${PAYLOAD_PATH}" --jq '.html_url')"
      echo "Updated secret anchor gist: ${GIST_URL}"
    fi
    ;;
  *)
    echo "Usage: $0 {backup|verify}" >&2
    exit 2
    ;;
esac
