# Stream 5: Monitoring, Governance & CLI (ops) — progress notes

Branch: `feat/apex-ops` (from develop c12a871).

## Status
- [x] LedgerStore: apexlive-compatible hash-chained JSONL, flock multi-process locking (`src/apex/monitoring/ledger.py`)
- [x] Anchoring: local-file + secret-gist backends, history verification (`src/apex/monitoring/anchor.py`)
- [x] Fixture copy of live shadow ledgers: `tests/fixtures/ops_shadow_ledgers/` (copied read-only)
- [x] DriftMonitor (`src/apex/monitoring/drift.py`), supervisor (`supervisor.py`), controls adapter (`controls.py`)
- [x] Governance: audit trail, registry, code-hash verifier
- [x] CLI
- [ ] Tests for drift/supervisor/governance/cli
- [ ] Runbooks
- [ ] PR + merge

## Notes for successors
- governance (L2) must not import monitoring (L7); audit trail has its own canonical JSON.
- `apex.risk` KillSwitch protocol has no release/resume; CLI uses `FileRiskControl` (apexlive controls file format). See PR "Needs contract change".
- Never point commands at /workspace/apex-shadow (production).
