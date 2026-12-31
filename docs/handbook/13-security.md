# 13 Security

Policy and reporting: [SECURITY.md](../../SECURITY.md).

## Credentials and secrets

- Secrets come only from environment variables (or the owner's vault; no Vault client is in the repository). `SecretStr` prevents accidental printing.
- Configuration files containing `password`, `secret`, `api_key`, `api_secret`, `token`, `mt5_investor_password` or `mt5_trading_password` are rejected.
- `.env`, `*.pem`, `*.key` and similar files are gitignored. [.env.example](../../.env.example) contains placeholders only.
- The optional HTTPS calendar feed reads an API key from a caller-named environment variable and does not log it.

## Account isolation

APEX connects to MT5 only through the read-only bridge on `127.0.0.1`. The bridge whitelist excludes all order functions. The current demo session reports `trade_allowed = True`, so the whitelist, not the account permission, is what keeps access read-only ([03](03-account-connection.md)).

## Execution safety

See [08](08-risk-controls.md#what-prevents-unauthorized-or-unapproved-orders).

## Audit logging

Decision ledgers are SHA-256 hash chained and anchored off-box in a GitHub secret gist. A secret gist is unlisted, not private. Ledgers contain paper decisions and no secrets. Risk decisions are HMAC signed. `ModificationRiskGate` no longer ships a public default signing key.

## Demo signing key

The configured key file (`APEX_RISK_SIGNING_KEY_FILE`, default `/workspace/apex-demo-live/secrets/risk_signing_key`) is authoritative for `scripts/demo_runner_supervisor.sh start` and `scripts/demo_runner_restart.sh`. Both use `scripts/demo_signing_key.sh` to load it and require the file to exist, be non-empty and have mode `600`. If an inherited `APEX_RISK_SIGNING_KEY` differs from the file, startup is refused before any change to MT5, the bridges or `common.ini`, and the error reports only the first 12 hexadecimal characters of each key's SHA-256 fingerprint. To restart with the file key, run the script with `env -u APEX_RISK_SIGNING_KEY`. A matching inherited key is accepted. The emergency `kill-switch` command emits a CRITICAL message on a mismatch but continues with the key file so an operator can still halt trading. Neither script prints the key.

## Dependency audit

CI runs `pip-audit` on runtime and development dependencies.

## Recovery

See [12](12-troubleshooting-recovery.md) and [backup-restore.md](../runbooks/backup-restore.md).
