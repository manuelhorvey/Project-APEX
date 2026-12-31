#!/usr/bin/env bash
# Shared signing-key loader for the APEX demo supervisor and restart script.
# The configured key file is authoritative. Never print a key.

signing_key_fingerprint() {
  # Hash stdin so the secret never appears in a process argument list.
  sha256sum | cut -c1-12
}

load_signing_key() {
  local on_mismatch="${1:-refuse}"
  local had_xtrace=0
  case "$-" in
    *x*) had_xtrace=1; set +x ;;
  esac
  if [[ ! -f "$KEY_FILE" ]]; then
    echo "ERROR: signing key file not found: $KEY_FILE" >&2
    exit 1
  fi
  local mode file_key file_fp env_fp
  mode="$(stat -c '%a' "$KEY_FILE")"
  if [[ "$mode" != "600" ]]; then
    echo "ERROR: signing key file must be mode 600 (got $mode)." >&2
    exit 1
  fi
  if [[ ! -r "$KEY_FILE" ]]; then
    echo "ERROR: signing key file is not readable: $KEY_FILE" >&2
    exit 1
  fi
  file_key="$(tr -d '\n' < "$KEY_FILE")"
  if [[ -z "$file_key" ]]; then
    echo "ERROR: signing key file is empty." >&2
    exit 1
  fi
  file_fp="$(printf '%s' "$file_key" | signing_key_fingerprint)"
  if [[ -n "${APEX_RISK_SIGNING_KEY:-}" ]]; then
    env_fp="$(printf '%s' "$APEX_RISK_SIGNING_KEY" | signing_key_fingerprint)"
    if [[ "$env_fp" != "$file_fp" ]]; then
      if [[ "$on_mismatch" == "emergency" ]]; then
        echo "CRITICAL: inherited APEX_RISK_SIGNING_KEY differs from $KEY_FILE (environment sha256=$env_fp, file sha256=$file_fp). Using the key file for the emergency kill switch." >&2
      else
        echo "ERROR: CRITICAL: inherited APEX_RISK_SIGNING_KEY differs from $KEY_FILE (environment sha256=$env_fp, file sha256=$file_fp). Refusing to start; unset APEX_RISK_SIGNING_KEY and retry." >&2
        exit 1
      fi
    fi
  fi
  APEX_RISK_SIGNING_KEY="$file_key"
  export APEX_RISK_SIGNING_KEY
  if [[ "$had_xtrace" == "1" ]]; then
    # xtrace stays disabled for the calling shell to avoid tracing exported secrets.
    echo "WARNING: shell tracing disabled while handling the signing key." >&2
  fi
}
