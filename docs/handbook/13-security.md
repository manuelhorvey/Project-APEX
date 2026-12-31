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

## Dependency audit

CI runs `pip-audit` on runtime and development dependencies.

## Recovery

See [12](12-troubleshooting-recovery.md) and [backup-restore.md](../runbooks/backup-restore.md).
