# Project APEX Operational Runbooks

These runbooks cover the paper-only shadow stack and the production `apex` CLI
(`src/apex`). APEX places **no orders**: execution stays hard-disabled behind
`apex.execution.ExecutionInterlock` until the owner explicitly approves demo
paper trading (see [paper-trading-enablement.md](paper-trading-enablement.md)).

| Runbook | Purpose |
| --- | --- |
| [daily-operations.md](daily-operations.md) | Routine health, ledger, drift and backup checks |
| [incident-response.md](incident-response.md) | Feed outage, bridge hang, breaker trip, kill switch, ledger mismatch |
| [restart-boot-recovery.md](restart-boot-recovery.md) | Restarting services and recovering after a reboot |
| [economic-calendar.md](economic-calendar.md) | Refreshing the economic calendar and recovering from a stale or missing snapshot |
| [backup-restore.md](backup-restore.md) | Off-box ledger backup, anchoring, verification and restore |
| [release-procedure.md](release-procedure.md) | Releasing code to `develop`/`main` and deploying |
| [paper-trading-enablement.md](paper-trading-enablement.md) | Checklist that requires explicit owner approval |
| [mt5-demo-micro-order-verification.md](mt5-demo-micro-order-verification.md) | One-time MT5 demo micro-order verification for checkpoints 8, 9, and 10 (shipped disabled) |

Conventions: all times are UTC. The production shadow directory is
`/workspace/apex-shadow`; the CLI never defaults to it, so pass
`--shadow-dir /workspace/apex-shadow` deliberately. Never edit, truncate or
rewrite a ledger file by hand.

- [Demo trading enablement](demo-trading-enablement.md) — owner approvals, pre-flight guards, start, verification, and rollback for Exness Pro demo 436921728.
- [Demo trading operations](demo-trading-operations.md) — supervisor commands, `status.json`/`alerts.jsonl`/`order_audit.jsonl` monitoring, kill-switch reduce-only flatten, and coexistence with 18812.
